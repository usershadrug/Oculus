"""Подключение Qwen-VL. Два способа, оба опциональные:


1. HTTP, OpenAI-совместимый API (Ollama, vLLM, LM Studio, DashScope):
       QWEN_VL_URL=http://localhost:11434/v1  QWEN_VL_MODEL=qwen2.5vl:7b
   Если ничего не задано, при старте проверяется локальная Ollama: если в ней есть
   модель с «qwen» и «vl» в названии — она подключается автоматически.
2. Локально через transformers (нужны transformers, torch, accelerate):
       QWEN_VL_LOCAL=Qwen/Qwen2.5-VL-3B-Instruct   (id на Hugging Face или путь к папке)


Нет ни того, ни другого → available = False, приложение работает в режиме «только запись».
"""


from __future__ import annotations


import base64
import io
import json
import os
import threading
import time
import socket
import urllib.request
import urllib.error
from urllib.parse import quote
from providers import DEFAULTS, GEMINI_URL, environment_key


from PIL import Image


from config import log
from model_response import final_text, openai_answer, EmptyModelResponse


OLLAMA_URL = "http://localhost:11434"


class ModelUnavailable(RuntimeError):
    pass


class QwenVL:
    def __init__(self, url: str | None = None, model: str | None = None, local_model: str | None = None,
                 api_key: str | None = None, autodetect: bool = True, provider: str = "qwen", offline: bool = False) -> None:
        if provider not in DEFAULTS:
            raise ValueError("Unknown provider")
        self.offline = offline
        self.provider = provider
        self._gemini_model = None
        self._profiles = {}
        defaults = DEFAULTS[provider]
        self.url = (url or os.environ.get("QWEN_VL_URL", "") if provider == "qwen"
                    else url or defaults["url"]).rstrip("/")
        self.model = model or (os.environ.get("QWEN_VL_MODEL", "qwen-vl-plus")
                               if provider == "qwen" else defaults["model"])
        self.local_model = local_model or os.environ.get("QWEN_VL_LOCAL", "")
        self.api_key = api_key if api_key is not None else environment_key(provider)
        if provider == "gemini":
            self.url = (url or GEMINI_URL).rstrip("/")
            self.model = model or "auto"
            if not self.offline:
                self.local_model = ""
        self._lock = threading.Lock()   # одна генерация за раз (анализ и чат делят модель)
        self._activity_lock = threading.Lock()
        self._active_requests = 0
        self.request_timeout = 60
        self.local_timeout = 120
        self.max_response_tokens = 1200
        self.disable_thinking = True
        self._request_state = threading.local()
        self._hf = None                 # (processor, model) после ленивой загрузки
        self.load_error: str | None = None


        if not self.offline and provider == "qwen" and not self.url and not self.local_model and autodetect:
            self._autodetect_ollama()
        if self.local_model and (not self.url or self.offline) and not self._transformers_installed():
            self.load_error = "для QWEN_VL_LOCAL нужны пакеты transformers и torch (pip install -r requirements-qwen.txt)"
            log.warning("Qwen-VL: %s", self.load_error)
            self.local_model = ""


    # ---------- статус ----------
    @property
    def backend(self) -> str | None:
        if self.offline:
            return "transformers" if self.local_model else None
        if self.provider == "gemini":
            return "gemini" if self.api_key else None
        if self.url:
            if self.provider in ("deepseek", "claude") and not self.api_key:
                return None
            if self.provider == "claude":
                return "claude"
            return "http"
        if self.local_model:
            return "transformers"
        return None


    @property
    def available(self) -> bool:
        return self.backend is not None


    @property
    def busy(self) -> bool:
        with self._activity_lock:
            return self._active_requests > 0 or self._lock.locked()

    def describe(self) -> str:
        if self.offline:
            return f"Local / Offline · {self.local_model or 'select a local model'}"
        if self.provider == "gemini":
            return f"Gemini · {self._gemini_model or self.model}" if self.available else "Gemini is not connected — add an API key"
        if self.provider == "claude":
            return f"Claude · {self.model}" if self.available else "Claude is not connected — add an API key"
        if self.provider == "deepseek":
            return f"DeepSeek · {self.model}" if self.available else "DeepSeek is not connected — add an API key"
        if self.backend == "http":
            return f"Qwen · {self.model}"
        if self.backend == "transformers":
            return f"Qwen: {self.local_model} (transformers)"
        return "Qwen is not connected — recording only"


    @staticmethod
    def _transformers_installed() -> bool:
        import importlib.util
        return all(importlib.util.find_spec(m) is not None for m in ("transformers", "torch"))


    def _autodetect_ollama(self) -> None:
        if self.offline:
            return
        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=0.15):
                pass
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=0.4) as resp:
                names = [m.get("name", "") for m in json.load(resp).get("models", [])]
        except Exception:  # noqa: BLE001 — Ollama not running
            return
        for name in names:
            low = name.lower()
            if "qwen" in low and "vl" in low:
                self.url, self.model = f"{OLLAMA_URL}/v1", name
                log.info("Qwen-VL: найдена в Ollama — %s", name)
                return


    # ---------- генерация ----------
    def generate(self, prompt: str, images: list[bytes] | None = None, max_tokens: int = 300, cancel=None, priority=False) -> str:
        """Bounded queue wait + request deadline; never return an empty/think-only reply."""
        if not self.available:
            raise ModelUnavailable("ИИ-модель не подключена")
        budget = float(self.local_timeout if self.backend == 'transformers' else self.request_timeout)
        self._request_state.deadline = time.monotonic() + max(1., budget)
        self._request_state.cancel = cancel
        queue_deadline = min(self._request_state.deadline, time.monotonic() + 8.)
        owns_lock = False
        while not owns_lock:
            owns_lock = self._lock.acquire(timeout=.05)
            if owns_lock:
                break
            self._check_request()
            # Stateless cloud transports can serve one explicit user question beside a
            # slow background request. Local transformers remain strictly serialized.
            if priority and self.backend != 'transformers':
                break
            if time.monotonic() >= queue_deadline:
                raise ModelUnavailable('Локальная модель занята предыдущим запросом. Дождитесь завершения загрузки или генерации; вопрос не отправлен повторно.')
        with self._activity_lock:
            self._active_requests += 1
        try:
            self._check_request()
            if self.backend == "gemini":
                result = self._generate_gemini(prompt, images or [], max_tokens, cancel)
            elif self.backend == "claude":
                result = self._generate_anthropic(prompt, images or [], max_tokens)
            elif self.backend == "http":
                result = self._generate_http(prompt, images or [], max_tokens)
            else:
                result = self._generate_local(prompt, images or [], max_tokens)
            self._check_request()
            return final_text(result)
        except EmptyModelResponse as exc:
            raise ModelUnavailable(str(exc)) from None
        except (TimeoutError, socket.timeout):
            raise ModelUnavailable('Превышено время ожидания модели. Проверьте сеть или выберите более быструю vision-модель.') from None
        finally:
            with self._activity_lock:
                self._active_requests -= 1
            if owns_lock:
                self._lock.release()

    def _check_request(self):
        cancel = getattr(self._request_state, 'cancel', None)
        if cancel is not None and cancel.is_set():
            raise ModelUnavailable('Запрос отменён')
        if time.monotonic() >= getattr(self._request_state, 'deadline', float('inf')):
            raise ModelUnavailable('Превышено время ожидания модели. Ответ не получен; повторите вопрос или выберите более быструю модель.')

    def _json_request(self, request):
        if self.offline:
            raise ModelUnavailable('Offline: HTTP запрещён')
        deadline = getattr(self._request_state, 'deadline', time.monotonic() + self.request_timeout)
        self._check_request()
        hints = {400:'Bad request — check model name, vision support, and Base URL.',
                 401:'Invalid API key.',402:'Insufficient balance / billing required.',403:'Access denied for this model or region.',
                 404:'Model or API endpoint not found.',408:'Request timed out.',
                 429:'Rate limit or quota exceeded.',502:'Provider temporarily unavailable.',
                 503:'Провайдер перегружен.',504:'Провайдер не успел ответить.'}
        try:
            with urllib.request.urlopen(request, timeout=max(.1,deadline-time.monotonic())) as response:
                chunks=[]
                size=0
                while True:
                    self._check_request()
                    remaining=deadline-time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('Превышено время ожидания ответа API.')
                    # read1 returns after a raw read, allowing an overall (not per-chunk) deadline.
                    sock=getattr(getattr(getattr(response, 'fp', None), 'raw', None), '_sock', None)
                    if sock is not None:
                        sock.settimeout(max(.1,remaining))
                    chunk=(response.read1(65536) if hasattr(response,'read1') else response.read(65536))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > 16*1024*1024:
                        raise ModelUnavailable('Ответ API слишком велик.')
                self._check_request()
                raw=b''.join(chunks).decode('utf-8',errors='replace').strip()
        except urllib.error.HTTPError as exc:
            raise ModelUnavailable(f'HTTP {exc.code}. ' + hints.get(exc.code, 'Ошибка провайдера; повторите позже.')) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise ModelUnavailable('Превышено время ожидания API. Проверьте сеть или смените модель.') from None
            raise ModelUnavailable('Не удалось соединиться с API. Проверьте сеть и Base URL.') from None
        if not raw:
            raise ModelUnavailable('API вернул пустое тело ответа. Попробуйте другую vision-модель.')
        try:
            data=json.loads(raw)
        except ValueError:
            raise ModelUnavailable('API вернул не JSON. Проверьте Base URL: нужен адрес API, не страница сайта.') from None
        if not isinstance(data,dict):
            raise ModelUnavailable('API вернул JSON неподдерживаемого формата.')
        return data

    def _build_http_request(self, prompt: str, images: list[bytes], max_tokens: int):
        if images:
            content: object = [{"type": "text", "text": prompt}]
            for jpeg in images:
                b64 = base64.b64encode(jpeg).decode()
                content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        else:
            content = prompt
        body: dict = {"model": self.model, "temperature": 0.2, "max_tokens": max_tokens,
                      "messages": [{"role": "user", "content": content}], "stream": False}
        if 'openrouter.ai' in self.url and self.model == 'auto':
            body['model'] = 'openrouter/auto'
        if self.disable_thinking:
            if 'openrouter.ai' in self.url:
                body['reasoning'] = {'effort': 'none', 'exclude': True}
            elif 'qwen3' in self.model.lower() and 'dashscope' in self.url:
                body['enable_thinking'] = False
            elif 'qwen3' in self.model.lower() and 'localhost' in self.url:
                body['chat_template_kwargs'] = {'enable_thinking': False}
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json',
                   'User-Agent': 'oculus/1.0'}
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        return urllib.request.Request(f'{self.url}/chat/completions', data=json.dumps(body).encode(), headers=headers)

    def _generate_http(self, prompt: str, images: list[bytes], max_tokens: int) -> str:
        if self.offline:
            raise ModelUnavailable("Offline: HTTP запрещён")
        # Official api.deepseek.com endpoints are text-only and reject image_url blocks with HTTP 400.
        use_images = images
        if self.provider == 'deepseek' and 'api.deepseek.com' in self.url and images:
            req = self._build_http_request(prompt, use_images, max_tokens)
            try:
                return openai_answer(self._json_request(req))
            except ModelUnavailable as exc:
                if 'HTTP 400' not in str(exc):
                    raise
                # Retry as text-only so official DeepSeek API connects and answers using window metadata
                fallback_req = self._build_http_request(prompt, [], max_tokens)
                try:
                    return openai_answer(self._json_request(fallback_req))
                except EmptyModelResponse as inner:
                    raise ModelUnavailable(str(inner)) from None
            except EmptyModelResponse as exc:
                raise ModelUnavailable(str(exc)) from None
        req = self._build_http_request(prompt, use_images, max_tokens)
        try:
            return openai_answer(self._json_request(req))
        except EmptyModelResponse as exc:
            raise ModelUnavailable(str(exc)) from None

    def _generate_anthropic(self, prompt: str, images: list[bytes], max_tokens: int) -> str:
        """Call Anthropic's Messages API with text and JPEG image blocks."""
        if self.offline:
            raise ModelUnavailable("Offline: HTTP is disabled")
        content: list[dict] = [{"type": "text", "text": prompt}]
        for jpeg in images:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(jpeg).decode("ascii"),
                },
            })
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "messages": [{"role": "user", "content": content}],
        }
        endpoint = self.url.rstrip("/")
        endpoint += "/messages" if endpoint.endswith("/v1") else "/v1/messages"
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "User-Agent": "oculus/1.0",
            },
        )
        data = self._json_request(request)
        answer = "\n".join(
            block.get("text", "") for block in data.get("content", [])
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        if not answer:
            raise ModelUnavailable("Anthropic returned an empty text response.")
        return answer

    def _gemini_request(self, suffix, body=None):
        if self.offline:
            raise ModelUnavailable("Offline: Gemini запрещён")
        request = urllib.request.Request(self.url + suffix,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key})
        return self._json_request(request)

    def _resolve_gemini_model(self, cancel=None):
        if self.model != "auto":
            return self.model.removeprefix("models/")
        if self._gemini_model:
            return self._gemini_model
        models = []
        suffix = "/models?pageSize=1000"
        for _ in range(5):
            if cancel is not None and cancel.is_set():
                raise ModelUnavailable("Запрос отменён")
            result = self._gemini_request(suffix)
            models.extend(m.get("name", "").removeprefix("models/") for m in result.get("models", [])
                          if "generateContent" in m.get("supportedGenerationMethods", []))
            token = result.get("nextPageToken")
            if not token:
                break
            suffix = "/models?pageSize=1000&pageToken=" + quote(token, safe="")
        choices = [m for m in models if m.startswith("gemini-") and "flash" in m and
                   not any(x in m for x in ("image", "tts", "audio", "live", "robotics", "computer-use", "embedding"))]
        # Cheap, fast vision-capable models first; only models reported by this key.
        preferred = ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]
        stable = sorted((m for m in choices if "preview" not in m and "exp" not in m), reverse=True)
        ordered = [m for m in preferred if m in choices] + stable + sorted(choices, reverse=True)
        if not ordered:
            raise ModelUnavailable("У ключа не найдена подходящая Gemini Flash. Проверьте доступ или укажите модель вручную.")
        self._gemini_model = ordered[0]
        return self._gemini_model


    def _generate_gemini(self, prompt, images, max_tokens, cancel=None):
        model = self._resolve_gemini_model(cancel)
        if cancel is not None and cancel.is_set():
            raise ModelUnavailable("Запрос отменён")
        parts = [{"text": prompt}] + [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image).decode()}} for image in images]
        config = {"temperature": 0.2, "maxOutputTokens": max(2048, max_tokens + 1024)}
        if model.startswith("gemini-2.5-flash"):
            config["thinkingConfig"] = {"thinkingBudget": 0}
            config["maxOutputTokens"] = max_tokens
        data = self._gemini_request("/models/" + quote(model, safe="-._") + ":generateContent",
                                    {"contents": [{"role": "user", "parts": parts}], "generationConfig": config})
        candidates = data.get("candidates", [])
        if not candidates:
            reason = data.get("promptFeedback", {}).get("blockReason", "EMPTY_RESPONSE")
            raise ModelUnavailable("Gemini не вернул ответ: " + str(reason)[:80])
        candidate = candidates[0]
        if candidate.get("finishReason") not in (None, "STOP"):
            raise ModelUnavailable("Gemini прервал ответ: " + str(candidate["finishReason"])[:80])
        answer = "\n".join(p["text"] for p in candidate.get("content", {}).get("parts", []) if p.get("text") and not p.get("thought")).strip()
        if not answer:
            raise ModelUnavailable("Gemini вернул пустой текст; проверьте доступ к vision-модели.")
        return answer


    def _load_local(self):
        if self._hf is not None:
            return self._hf
        log.info("Qwen-VL: загружаю %s через transformers (первый раз может занять несколько минут)…",
                 self.local_model)
        __import__("torch")
        import transformers
        from transformers import AutoProcessor


        model_cls = None
        for cls_name in ("AutoModelForImageTextToText", "AutoModelForVision2Seq",
                         "Qwen2_5_VLForConditionalGeneration", "Qwen2VLForConditionalGeneration"):
            model_cls = getattr(transformers, cls_name, None)
            if model_cls is not None:
                break
        if model_cls is None:
            raise ModelUnavailable("в этой версии transformers нет классов Qwen-VL — обновите transformers")
        processor = AutoProcessor.from_pretrained(self.local_model, local_files_only=self.offline)
        try:
            model = model_cls.from_pretrained(self.local_model, torch_dtype="auto", device_map="auto", local_files_only=self.offline)
        except (ImportError, ValueError):  # нет accelerate → грузим на CPU
            model = model_cls.from_pretrained(self.local_model, torch_dtype="auto", local_files_only=self.offline)
        model.eval()
        self._hf = (processor, model)
        return self._hf


    def _generate_local(self, prompt: str, images: list[bytes], max_tokens: int) -> str:
        try:
            processor, model = self._load_local()
        except ModelUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ModelUnavailable(f"не удалось загрузить {self.local_model}: {exc}") from exc
        import torch


        pil_images = []
        for jpeg in images:
            img = Image.open(io.BytesIO(jpeg)).convert("RGB")
            img.thumbnail((896, 504))           # меньше пикселей → меньше визуальных токенов
            pil_images.append(img)
        messages = [{"role": "user", "content": [*({"type": "image"} for _ in pil_images),
                                                 {"type": "text", "text": prompt}]}]
        text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=not self.disable_thinking)
        inputs = processor(text=[text], images=pil_images or None, return_tensors="pt").to(model.device)
        from transformers import StoppingCriteria, StoppingCriteriaList
        owner = self
        class StopRequest(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):
                cancel = getattr(owner._request_state, 'cancel', None)
                return ((cancel is not None and cancel.is_set()) or
                        time.monotonic() >= getattr(owner._request_state, 'deadline', float('inf')))
        self._check_request()
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=max_tokens, do_sample=False,
                                 stopping_criteria=StoppingCriteriaList([StopRequest()]))
        self._check_request()
        trimmed = out[:, inputs["input_ids"].shape[1]:]
        return processor.batch_decode(trimmed, skip_special_tokens=True)[0].strip()