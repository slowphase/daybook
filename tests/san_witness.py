"""One inert loopback endpoint. Only the preflighted WebKit SAN supervisor launches it."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import ssl
import socket
from urllib.parse import urlsplit

def record(phase,event):
    with Path("handshakes").open("a") as f:
        print(phase,event,file=f)

def serve():
    origin=urlsplit(os.environ["PUBLIC_ORIGIN"])
    expected={"dev":("127.0.0.1",19441),"qa":("127.0.0.2",19442)}[os.environ["APP_ENV"]]
    if (origin.hostname,origin.port)!=expected or os.environ.get("DAYBOOK_LIVE_AUTHORIZED")!="isolated-synthetic":
        raise SystemExit("Unapproved witness address")
    contexts={}
    for prefix in ("TLS","NEGATIVE"):
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(os.environ[prefix+"_CERT"],os.environ[prefix+"_KEY"])
        ctx.options|=ssl.OP_NO_TICKET
        ctx.num_tickets=0
        contexts[prefix]=ctx

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            body=b"daybook-control"
            self.send_response(200)
            self.send_header("Content-Type","text/html")
            self.send_header("Cache-Control","no-store")
            self.send_header("Connection","close")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    class Witness(HTTPServer):
        def get_request(self):
            sock,addr=super().get_request()
            sock.settimeout(4)
            # Select at ClientHello, not TCP accept. A speculative TCP connection
            # must not pin the previous phase. Each HTTP response closes the socket.
            try:
                if not sock.recv(1,socket.MSG_PEEK):
                    raise ConnectionAbortedError()
                phase=Path("phase").read_text()
                ctx=contexts["TLS" if phase in ("before","after") else "NEGATIVE"]
                # CPython 3.13.18 on the pinned runner. Observe only outgoing
                # handshake message types. Do not export message bytes or keys.
                def message(conn,direction,version,content_type,msg_type,data):
                    if direction=="write" and content_type==22 and msg_type==11:
                        record(phase,"sent-valid" if ctx is contexts["TLS"] else "sent-mismatch")
                ctx._msg_callback=message
                try:
                    tls=ctx.wrap_socket(sock,server_side=True)
                except OSError as exc:
                    record(phase,"peer-certificate-alert" if getattr(exc,"reason",None) in
                           ("SSLV3_ALERT_BAD_CERTIFICATE","SSLV3_ALERT_CERTIFICATE_UNKNOWN") else "closed")
                    raise
                record(phase,"accepted")
                return tls,addr
            except BaseException:
                sock.close()
                raise
    with Witness(expected,Handler) as server:
        server.serve_forever()

if __name__=="__main__":serve()
