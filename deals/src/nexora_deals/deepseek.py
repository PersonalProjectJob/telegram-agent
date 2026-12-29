"""One DeepSeek answer with its own web search: `deepseek.py MODEL`, prompt on stdin, JSON on stdout.

A process of its own, so that agent.py can stop it like any CLI. The key is the one saved in Bot Hub.
"""
import http.client
import json
import re
import sys
from pathlib import Path

HOST = 'api.deepseek.com'
KEY = Path.home() / '.config/bot-agents/deepseek.json'
FAILURES = {401: 'the API key was refused', 402: 'out of credit', 429: 'rate limited'}
# DeepSeek runs both on its side. It takes no response_format next to them, so the prompt asks for JSON.
TOOLS = [{'type': 'deepseek_web_search'}, {'type': 'deepseek_read_url'}]


def ask(model, prompt):
    try:
        key = json.loads(KEY.read_text('ascii'))['key']
    except (OSError, ValueError, KeyError, TypeError):
        return {'is_error': True, 'error': 'no API key saved in Bot Hub'}
    body = json.dumps({'model': model, 'messages': [{'role': 'user', 'content': prompt}], 'tools': TOOLS})
    try:
        connection = http.client.HTTPSConnection(HOST, timeout=900)
        connection.request('POST', '/chat/completions', body.encode('utf-8'),
                           {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        response = connection.getresponse()
        raw = response.read(20_000_000)
        if response.status != 200:
            return {'is_error': True, 'error': FAILURES.get(response.status, f'HTTP {response.status}')}
        reply = json.loads(raw)
        text = reply['choices'][0]['message']['content']
        found = text[text.index('{'):text.rindex('}') + 1]  # it may put words or a fence around the JSON
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        return {'is_error': True, 'error': f'no usable answer ({type(error).__name__})'}
    # Search results are numbered with a fragment (".../page/#1") that is not part of the address.
    return {'response': re.sub(r'(https?://[^\s"]+?)#\d+(?=")', r'\1', found),
            'model': reply.get('model'), 'usage': reply.get('usage')}


if __name__ == '__main__':
    result = ask(sys.argv[1], sys.stdin.buffer.read().decode('utf-8'))
    print(json.dumps(result))
    raise SystemExit(1 if result.get('is_error') else 0)
