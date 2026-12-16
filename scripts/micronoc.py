import re, time, json
from datetime import datetime
from netmiko import ConnectHandler

PASSWORD = "CHANGE_ME"
HOSTS = {"A": "192.168.83.51", "B": "192.168.83.52"}
SRC, DST = "192.168.10.1", "192.168.20.10"


def connect(site):
    return ConnectHandler(device_type="fortinet", host=HOSTS[site],
                          username="admin", password=PASSWORD)


def probe(c):
    """Ping de bout en bout depuis FW-A. True si au moins une réponse."""
    c.send_command("execute ping-options source " + SRC)
    c.send_command("execute ping-options repeat-count 2")
    c.send_command("execute ping-options timeout 1")
    out = c.send_command("execute ping " + DST, read_timeout=30)
    m = re.search(r"(\d+) packets received", out)
    return bool(m and int(m.group(1)) > 0)


def port_status(c, port):
    out = c.send_command("get system interface physical")
    m = re.search(r"\[" + port + r"\].*?status: (\w+)", out, re.S)
    return m.group(1) if m else "unknown"


def log(event, **data):
    data.update(event=event, time=datetime.now().isoformat(timespec="seconds"))
    with open("events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False) + "\n")


def restore(a, b):
    a.send_config_set(["config system interface", "edit port3",
                       "set status up", "end"])
    b.send_config_set(["config router static", "edit 1",
                       "set status enable", "end"])


def main():
    a, b = connect("A"), connect("B")
    restore(a, b)          # on part toujours d'un état propre
    time.sleep(5)

    if not probe(a):
        print("Réseau en panne AVANT le test. Reviens à la phase 0.")
        return
    print("[OK] état nominal : PC-A joint PC-B")

    input("Appuie sur Entrée pour injecter la panne (FW-A port3 down)... ")
    t_fault = time.time()
    a.send_config_set(["config system interface", "edit port3",
                       "set status down", "end"])
    print("[PANNE] port3 mis down sur FW-A")
    log("fault_injected", device="FW-A", port="port3")

    # 1. DÉTECTION
    while probe(a):
        time.sleep(1)
    t_detect = time.time()
    mttd = t_detect - t_fault
    print(f"[DETECT] perte détectée, MTTD = {mttd:.1f} s")
    log("detected", mttd_s=round(mttd, 1))

    # 2. CAUSE RACINE
    if port_status(a, "port3") == "down":
        cause = "FW-A port3 down (lien primaire HS)"
        print("[RCA]", cause)
        log("root_cause", cause=cause)
    else:
        print("[RCA] cause inconnue : intervention manuelle")
        log("root_cause", cause="unknown")
        return

    # 3. REMÉDIATION : FW-B ne doit plus répondre via le lien mort
    b.send_config_set(["config router static", "edit 1",
                       "set status disable", "end"])
    print("[REMEDIATION] route primaire désactivée sur FW-B")
    log("remediation", action="disable static route 1 on FW-B")

    # 4. VÉRIFICATION
    while not probe(a):
        time.sleep(1)
    mttr = time.time() - t_fault
    print(f"[OK] service rétabli via port4, MTTR = {mttr:.1f} s")
    log("recovered", mttr_s=round(mttr, 1))

    input("Entrée pour remettre le lab à l'état normal... ")
    restore(a, b)
    print("[RESTORE] lab remis à l'état nominal")


main()
