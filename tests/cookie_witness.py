"""Non-forwarding HTTP header check for a synthetic WebKit probe only."""

async def app(scope,receive,send):
    status,body=403,b"blocked"
    if scope["method"]=="GET" and not scope["query_string"]:
        if scope["raw_path"]==b"/health":
            status,body=200,b"ready"
        elif scope["raw_path"] in (b"http://cookie-check.invalid/",b"/"):
            hosts=[v for k,v in scope["headers"] if k.lower()==b"host"]
            cookies=[v.strip() for k,v in scope["headers"] if k.lower()==b"cookie"]
            # Positive control blocks false passes on missing or stripped headers.
            if hosts==[b"cookie-check.invalid"] and cookies==[b"control=visible"]:
                status,body=200,b"control only"
    await send({"type":"http.response.start","status":status,
                "headers":[(b"content-type",b"text/plain"),(b"cache-control",b"no-store")]})
    await send({"type":"http.response.body","body":body})
