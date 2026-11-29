"""Validate final model text. Reasoning is never substituted for an answer."""
import re

class EmptyModelResponse(ValueError):
    pass


def final_text(value):
    if not isinstance(value, str):
        raise EmptyModelResponse('Модель не вернула текстовый ответ.')
    # Only a leading thinking section is protocol markup. Tags in user-facing
    # code/XML examples must not be deleted or silently corrupt code.
    text=value.strip()
    while re.match(r'^<think\b[^>]*>',text,flags=re.I):
        match=re.match(r'^<think\b[^>]*>.*?</think\s*>',text,flags=re.S|re.I)
        if match is None:
            text=''
            break
        text=text[match.end():].strip()
    if not text or not text.strip('` \r\n\t'):
        raise EmptyModelResponse('Модель вернула пустой ответ. Выберите другую vision-модель или проверьте лимит ответа в настройках ИИ.')
    return text


def openai_answer(data):
    if not isinstance(data, dict):
        raise EmptyModelResponse('Сервер вернул JSON неподдерживаемого формата.')
    if data.get('error'):
        # Provider bodies can contain the original prompt or credentials: do not echo them.
        error = data['error']
        code = str(error.get('code','UNKNOWN'))[:40] if isinstance(error,dict) else 'UNKNOWN'
        code = re.sub(r'[^\w-]', '', code)
        raise EmptyModelResponse(f'Ошибка API ({code}). Проверьте модель, квоту и доступ к vision.')
    choices = data.get('choices')
    if not isinstance(choices,list) or not choices or not isinstance(choices[0],dict):
        raise EmptyModelResponse('Сервер не вернул choices с ответом. Проверьте совместимость API и выбранную vision-модель.')
    choice = choices[0]
    message = choice.get('message') or {}
    if not isinstance(message,dict):
        raise EmptyModelResponse('Сервер не вернул message с ответом.')
    content = message.get('content')
    if isinstance(content,list):
        chunks=[]
        for part in content:
            if isinstance(part,dict) and part.get('type') in ('text','output_text'):
                value=part.get('text','')
                if isinstance(value,dict):
                    value=value.get('value','')
                if isinstance(value,str):
                    chunks.append(value)
        content='\n'.join(chunks)
    reason = choice.get('finish_reason')
    if message.get('refusal') or reason in ('content_filter','safety'):
        raise EmptyModelResponse('Модель отказалась отвечать или ответ заблокирован фильтром провайдера.')
    try:
        text=final_text(content)
    except EmptyModelResponse:
        if message.get('reasoning_content') or message.get('reasoning') or reason in ('length','max_tokens'):
            raise EmptyModelResponse('Модель потратила лимит на размышления и не вернула итоговый ответ. Отключите thinking, увеличьте лимит ответа или выберите не-thinking vision-модель.') from None
        if message.get('tool_calls'):
            raise EmptyModelResponse('Модель вернула вызов инструмента вместо текста. Выберите модель с обычным текстовым ответом.') from None
        raise
    if reason in ('length','max_tokens'):
        # Invalid truncated JSON remains invalid and will not become an executable plan.
        text += '\n\n[Ответ обрезан лимитом модели. Увеличьте лимит ответа в настройках ИИ.]'
    return text
