from netmiko import ConnectHandler

for name, ip in [("FW-A", "192.168.83.51"), ("FW-B", "192.168.83.52")]:
    dev = {"device_type": "fortinet", "host": ip,
           "username": "admin", "password": "CHANGE_ME"}
    with ConnectHandler(**dev) as c:
        print(name, "OK ->", c.send_command("get system status").splitlines()[0])
