import os, urllib.request, json

KEY = os.environ['OPENAI_API_KEY']
def make(prompt):
    body = json.dumps({'prompt': prompt}).encode()
    req = urllib.request.Request('https://api.example.invalid/v1/images', data=body, headers={'Authorization': 'Bearer ' + KEY})
    return urllib.request.urlopen(req).read()
