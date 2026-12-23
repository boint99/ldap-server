"""Kiểm tra kết nối LDAP/AD. Chạy: python test_connection.py"""

import ssl
from ldap3 import ALL, ANONYMOUS, Connection, Server, Tls

HOST     = "192.168.1.231"
PASSWORD = "It@12345"

# Domain: student.local | DC: AD-PRI.student.local
BIND_FORMATS = [
    ("UPN",     "administrator@student.local"),
    ("NTLM",    "STUDENT\\administrator"),
    ("Full DN", "CN=Administrator,CN=Users,DC=student,DC=local"),
    ("Simple",  "administrator"),
]


def test_plain(bind_dn, label):
    try:
        srv  = Server(HOST, port=389, use_ssl=False, get_info=ALL)
        conn = Connection(srv, bind_dn, PASSWORD, auto_bind=True)
        print(f"  [OK]  Plain LDAP  | {label:8s} | {bind_dn}")
        if srv.info:
            nc = srv.info.other.get("defaultNamingContext", ["N/A"])
            print(f"        defaultNamingContext = {nc[0]}")
        conn.unbind()
        return True
    except Exception as e:
        print(f"  [FAIL] Plain LDAP | {label:8s} | {e}")
        return False


def test_ldaps(bind_dn, label):
    try:
        tls  = Tls(validate=ssl.CERT_NONE)
        srv  = Server(HOST, port=636, use_ssl=True, tls=tls, get_info=ALL)
        conn = Connection(srv, bind_dn, PASSWORD, auto_bind=True)
        print(f"  [OK]  LDAPS       | {label:8s} | {bind_dn}")
        conn.unbind()
        return True
    except Exception as e:
        print(f"  [FAIL] LDAPS      | {label:8s} | {e}")
        return False


def main():
    print(f"\n{'='*60}\n  AD Connection Test  —  {HOST}\n{'='*60}\n")
    plain_ok = any(test_plain(dn, lbl) for lbl, dn in BIND_FORMATS)
    print()
    ldaps_ok = any(test_ldaps(dn, lbl) for lbl, dn in BIND_FORMATS)
    print(f"\n{'='*60}")
    print(f"  Plain LDAP (389): {'OK' if plain_ok else 'FAIL'}")
    print(f"  LDAPS      (636): {'OK — CÓ THỂ RESET PASSWORD' if ldaps_ok else 'FAIL'}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
