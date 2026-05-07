import urllib.request
req = urllib.request.Request('http://127.0.0.1:8000/api/auth/login', data=b'{"email":"test@test.com","password":"test"}', headers={'Content-Type': 'application/json'})
try:
    res = urllib.request.urlopen(req)
    print(res.read())
except Exception as e:
    print(e)
