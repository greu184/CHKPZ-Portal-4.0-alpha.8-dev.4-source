# Alpha 4.1 — LAN hotfix (no image rebuild needed)
For existing Alpha 4: extract this archive into the same directory, keep .env, secrets, DB volume and agent state. Run `sudo bash scripts/configure-lan.sh 10.77.101.127` replacing example IP by actual VM IP (`ip -4 -br addr`); or use 0.0.0.0 to bind all IPv4 interfaces. Only portal web is recreated. Image remains alpha.4 intentionally. New installations use install.sh, ask port and bind address. Binding can also be edited in .env (CHKPZ_BIND_IP).
Use only a trusted LAN test VM, never publish to the internet; 0.0.0.0 is all interfaces, not a LAN firewall. HTTP sends passwords unencrypted, production needs HTTPS/firewall. Docker published ports may bypass UFW rules; configure upstream firewall or Docker-aware filtering. 
## Other Docker projects
Publish only each application's web port, not databases or agent. Example service snippet:
```yaml
services:
  web:
    ports:
      - "${PROJECT_BIND_IP:-0.0.0.0}:${PROJECT_PORT:-8510}:8000"
```
Set PROJECT_BIND_IP to VM LAN IP, PROJECT_PORT unique (8510/8511/etc), container port to actual app listening port. App within container must listen 0.0.0.0. Apply within the project's directory: docker compose up -d --no-deps web (substitute actual service name). Projects using expose only are not externally reachable. Check docker compose ps and docker ps --format 'table {{.Names}}\t{{.Ports}}'. From Windows Test-NetConnection VM_IP -Port 8510. If unreachable verify VM network (bridged or routed), VLAN/ACL and port collisions. Agent is read-only; existing unrelated compose stacks are NOT rewritten automatically; port provisioning via portal belongs to later deploy stage.
