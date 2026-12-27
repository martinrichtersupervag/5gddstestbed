# FUNCTION – Decosis_ROS2

**Decosis_ROS2** (běží v externím 5G segmentu na `ros2-node`, CT `202`, `192.168.20.12`)

- **Soubory:** `decosis_ros2_node.py`, `generate_assets.py`, `klv.py`
- **Činnost:** Generuje 3 validní JPEG obrázky 400×400 px (`cervena.jpg`, `modra.jpg`, `zelena.jpg`) a posílá je 1× za sekundu s KLV metadaty (3 unikátní souřadnice WGS84 pro každý snímek) přes 5G bránu (`192.168.20.13`, TCP `5000`, `DSCP 46`) do `Decosis_gateway`.
- **NGVA hranice:** Nemá žádné přímé NGVA DDS účastníky; směrem do NGVA XCDR2 sběrnice jej zastupuje `Decosis_gateway` jako proxy Resource ID `3001` (`P_Video_PSM::C_Actual_Video_Source`).
- **Unit testy:** `test_decosis_ros2.py`.
