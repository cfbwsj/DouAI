"""Run the packaged DouAI server. The launcher's pipe owns its lifetime."""
import asyncio
import os
from pathlib import Path
import socket
import sys
import threading

import uvicorn


async def serve():
    lan = "--lan" in sys.argv
    tls = "--https" in sys.argv
    root = Path(os.environ["DOUAI_HOME"])
    root.mkdir(parents=True, exist_ok=True)
    os.environ["DOUAI_DEVICE"] = "cpu"
    os.environ["DOUAI_DB"] = str(root / "games.sqlite3")
    host = "0.0.0.0" if lan or tls else "127.0.0.1"
    port = int(os.environ.get("DOUAI_PORT", 8443 if tls else 8000))
    options = {}
    if tls:
        from secure import certificates
        from ipaddress import IPv4Address
        ip = str(IPv4Address(sys.argv[sys.argv.index("--https")+1]))
        key, cert = certificates(root / ".tls" / ip, ip)
        options.update(ssl_keyfile=str(key), ssl_certfile=str(cert))

    from main import app, agent
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning", **options))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        for number in range(port, min(65536, port+20)):
            try:
                sock.bind((host, number))
                break
            except OSError as error:
                if error.winerror not in (10048, 10013):
                    raise
        else:
            raise RuntimeError("没有可用的本地端口，请关闭冲突的程序。")

        def stop_on_close():
            sys.stdin.buffer.readline()
            server.should_exit = True

        threading.Thread(target=stop_on_close, daemon=True).start()
        task = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started and not task.done():
            await asyncio.sleep(.05)
        if server.started:
            state = agent.get_model_status()
            if not state["ready"]:
                server.should_exit = True
                raise RuntimeError(state["error"] or "模型未就绪")
            print("READY", sock.getsockname()[1], flush=True)
        await task


if __name__ == "__main__":
    asyncio.run(serve())
