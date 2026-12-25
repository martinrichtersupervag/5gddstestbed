# FUNCTION – Decosis_ROS2

**Decosis_ROS2** (běží na `ros2-node`, CT `202`, `192.168.20.12`)

- **Soubory:** `decosis_ros2_node.py`, `generate_assets.py`, `klv.py`
- **Činnost:** Generuje 3 validní JPEG obrázky 400×400 px (`cervena.jpg`, `modra.jpg`, `zelena.jpg`) a posílá je 1× za sekundu s KLV metadaty (3 unikátní náhodné souřadnice pro každý snímek) přes 5G bránu (`192.168.20.13`) do `Decosis_gateway`.
- **Unit testy:** `test_decosis_ros2.py` (3/3 OK).
