from netmiko import ConnectHandler

DEVICES = {"FW-A": "192.168.83.51", "FW-B": "192.168.83.52"}
PASSWORD = "CHANGE_ME"

for name, ip in DEVICES.items():
    with open(f"configs/{name}.conf", encoding="utf-8") as f:
        cmds = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    with ConnectHandler(device_type="fortinet", host=ip,
                        username="admin", password=PASSWORD) as c:
        c.send_config_set(cmds)
    print(name, "configuré")
