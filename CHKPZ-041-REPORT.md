# Alpha 4.1 LAN hotfix
Only deployment configuration and documentation changed; application image stays alpha.4. New default bind all IPv4 interfaces, configurable dedicated IP. DB and agent not published. Existing deployment can apply hotfix without rebuilding image or changing database. No automatic changes to third-party Docker projects. Host/LAN test must be done on target VM.
Validation: bash -n PASS, 8 unittest tests PASS (LAN bind/compose mapping and prior installer tests); real Docker/remote LAN NOT_RUN in executor. No change to IPC or DB contracts.
