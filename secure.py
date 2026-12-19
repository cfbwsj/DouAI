"""Optional local TLS launcher. No trust-store changes, no CA private key on disk."""
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
import os
from pathlib import Path
import socket

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
import uvicorn


def certificates(folder, address):
    folder.mkdir(mode=0o700, parents=True,exist_ok=True)
    key, cert = folder / "server.key", folder / "server.pem"
    ca_file = folder / "DouAI-local.crt"
    if key.exists() and cert.exists() and ca_file.exists():
        return key,cert
    if any(path.exists() for path in (key,cert,ca_file)):
        raise RuntimeError("TLS 目录缺少部分文件，请备份并移开该目录后重试")
    # Issue one server certificate for this IP and localhost, then discard the signing key.
    ca_key=ec.generate_private_key(ec.SECP256R1())
    server_key=ec.generate_private_key(ec.SECP256R1())
    now=datetime.now(timezone.utc)
    def base(name, pubkey):
        return (x509.CertificateBuilder()
                .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,name)]))
                .serial_number(x509.random_serial_number())
                .public_key(pubkey).not_valid_before(now-timedelta(minutes=5))
                .not_valid_after(now+timedelta(days=365)))
    name="DouAI Local "+address
    issuer=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,name)])
    ca=(base(name,ca_key.public_key()).issuer_name(issuer)
        .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
        .add_extension(x509.KeyUsage(False,False,False,False,False,True,True,False,False),critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),critical=False)
        .sign(ca_key,hashes.SHA256()))
    leaf=(base(address,server_key.public_key()).issuer_name(issuer)
          .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
          .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),x509.IPAddress(ip_address(address))]),critical=False)
          .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
          .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),critical=False)
          .sign(ca_key,hashes.SHA256()))
    with os.fdopen(os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
        f.write(server_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    cert.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    ca_file.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    return key,cert


if __name__=="__main__":
    addresses=list(dict.fromkeys(x for x in socket.gethostbyname_ex(socket.gethostname())[2]
                                 if ip_address(x).is_private and not ip_address(x).is_link_local))
    print("本机 IPv4",", ".join(addresses))
    host=os.getenv("DOUAI_LAN_IP") or input("请输入手机同一网络下的电脑 IPv4 地址 > ").strip()
    address=str(ip_address(host))
    port=int(os.getenv("DOUAI_PORT","8443"))
    folder=Path(__file__).resolve().parent/".tls"/address
    key,cert=certificates(folder,address)
    print("本机证书目录",folder)
    print(f"https://{address}:{port}/")
    uvicorn.run("main:app",host="0.0.0.0",port=port,access_log=False,
                ssl_keyfile=str(key),ssl_certfile=str(cert))
