# IMPLEMENTATION_PLAN – Decosis_Registry

1. Oficiální IDL `Vehicle_Configuration_1.0` uloženo v `IDL_FILES/`, Python typy generovány přes `idlc -l py`.
2. SQLite úložiště `registry_store.py` (4místné rozsahy, `0` rezervováno, konflikty, reset bez auto-reuse, Missing/Surplus).
3. Démon `decosis_registry_node.py` (`/metrics` na portu `9107`, `/status`, heartbeat `NodeStatus`, alarmy konfliktu).
4. Sdílený klient `ngva_registry_client.py` (verze `1.0.0`) pro ostatní `Decosis_*` uzly vč. `ProxyIdentityStore` pro `Decosis_ROS2`.
