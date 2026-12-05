"""Optional, model-independent AI planning adapter.

EZ-CAD never needs an AI service for normal operation. When a request does
not match a built-in composer, a configured provider may propose either

* an existing archetype plus options, or
* a list of modeling commands from the documented command vocabulary.

The reply is parsed as JSON data and validated against the whitelist in
``commands.py``. Nothing returned by a model is executed as code, and the
resulting geometry goes through the same verification as everything else.

Configuration (environment):
  EZCAD_AI_PROVIDER = none | ollama | openai_compatible   (default none)
  EZCAD_AI_URL      = http://127.0.0.1:11434 (ollama) or an OpenAI-compatible base URL
  EZCAD_AI_MODEL    = model name
  EZCAD_AI_KEY      = API key (openai_compatible only; optional for local servers)
"""
import json
import os
import urllib.request

from .commands import COMMANDS, PART_OPS
from .composers import REGISTRY

SYSTEM = ('You plan mechanical CAD for EZ-CAD. Reply with JSON only. Either '
          '{"archetype": one of %s, "options": {...}} when the request fits an archetype, or '
          '{"commands": [{"operation": ..., "parameters": {...}}, ...]} using only these operations: %s; '
          'part.feature ops: %s. Units are millimetres in feature arguments.')


def configured():
    return os.environ.get('EZCAD_AI_PROVIDER', 'none').lower() not in ('', 'none')


def _post(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json', **headers})
    with urllib.request.urlopen(req, timeout=float(os.environ.get('EZCAD_AI_TIMEOUT', '120'))) as r:
        return json.loads(r.read())


def ask(text):
    kind = os.environ.get('EZCAD_AI_PROVIDER', 'none').lower()
    system = SYSTEM % (sorted(REGISTRY), sorted(COMMANDS), sorted(PART_OPS))
    model = os.environ.get('EZCAD_AI_MODEL', 'llama3.1')
    if kind == 'ollama':
        url = os.environ.get('EZCAD_AI_URL', 'http://127.0.0.1:11434').rstrip('/') + '/api/chat'
        out = _post(url, {'model': model, 'stream': False, 'format': 'json',
                          'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': text}]}, {})
        content = out['message']['content']
    elif kind == 'openai_compatible':
        url = os.environ['EZCAD_AI_URL'].rstrip('/') + '/chat/completions'
        headers = {'Authorization': 'Bearer ' + os.environ['EZCAD_AI_KEY']} if os.environ.get('EZCAD_AI_KEY') else {}
        out = _post(url, {'model': model, 'response_format': {'type': 'json_object'},
                          'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': text}]}, headers)
        content = out['choices'][0]['message']['content']
    else:
        raise LookupError('No AI provider configured (EZCAD_AI_PROVIDER=none)')
    return validate(json.loads(content))


def validate(plan):
    """Accept only an archetype choice or whitelisted commands with JSON arguments."""
    if not isinstance(plan, dict):
        raise ValueError('Provider plan must be a JSON object')
    if 'archetype' in plan:
        if plan['archetype'] not in REGISTRY:
            raise ValueError('Provider chose an unknown archetype')
        opts = plan.get('options', {})
        if not isinstance(opts, dict) or set(opts) - {'units', 'material', 'process', 'printer'}:
            raise ValueError('Provider options outside the allowed set')
        return {'archetype': plan['archetype'], 'options': opts}
    cmds = plan.get('commands')
    if not isinstance(cmds, list) or not 1 <= len(cmds) <= 200:
        raise ValueError('Provider plan needs 1–200 commands')
    for c in cmds:
        if not isinstance(c, dict) or c.get('operation') not in COMMANDS or c['operation'] in ('design.export', 'session.undo', 'session.redo'):
            raise ValueError('Provider command not allowed: ' + str(c.get('operation') if isinstance(c, dict) else c))
        if c['operation'] == 'part.feature' and c.get('parameters', {}).get('op') not in PART_OPS:
            raise ValueError('Provider part operation not allowed')
        json.dumps(c, allow_nan=False)
    return {'commands': cmds}
