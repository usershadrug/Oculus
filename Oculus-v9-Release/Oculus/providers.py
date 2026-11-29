"""Provider defaults and backward-compatible, separate configuration profiles."""
import os

GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta'
QWEN_URL = 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1'
DEEPSEEK_URL = 'https://api.deepseek.com'
CLAUDE_URL = 'https://api.anthropic.com'

DEFAULTS = {
    'gemini': {'url': GEMINI_URL, 'model': 'auto'},
    # Keep Qwen's URL empty at startup so local Ollama auto-detection remains available.
    'qwen': {'url': '', 'model': 'qwen-vl-plus'},
    'deepseek': {'url': DEEPSEEK_URL, 'model': 'deepseek-chat'},
    'claude': {'url': CLAUDE_URL, 'model': 'claude-sonnet-4-5'},
}


def environment_key(provider):
    names = {
        'gemini': ('GEMINI_API_KEY', 'GOOGLE_API_KEY'),
        'qwen': ('QWEN_VL_API_KEY', 'DASHSCOPE_API_KEY'),
        'deepseek': ('DEEPSEEK_API_KEY',),
        'claude': ('ANTHROPIC_API_KEY', 'CLAUDE_API_KEY'),
    }.get(provider, ())
    return next((os.environ[n] for n in names if os.environ.get(n)), '')


def profiles_from_settings(config):
    profiles = config.get('profiles', {})
    result = {
        name: {**defaults, **(profiles.get(name, {}) if isinstance(profiles, dict) and isinstance(profiles.get(name), dict) else {})}
        for name, defaults in DEFAULTS.items()
    }
    # Auto-migrate invalid legacy DeepSeek default model name
    if result['deepseek'].get('model') == 'deepseek-flash':
        result['deepseek']['model'] = 'deepseek-chat'
    # v0.6 had a single flat Qwen profile.
    if 'profiles' not in config:
        result['qwen'].update({k: config[k] for k in ('url', 'model', 'api_key') if k in config})
    return result
