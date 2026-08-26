
D:\tmp\0825\三层图谱构建规范\scripts>python product_doc_md_exporter_optimized.py
开始解压文档: 5GC toB 26.0.0 & UEG 21.12.2 产品文档 02.hwics
文档解压完成: D:\tmp\0825\三层图谱构建规范\scripts\output\extracted_5GC toB 26.0.0 & UEG 21.12.2 产品文档 02
Traceback (most recent call last):
  File "D:\tmp\0825\三层图谱构建规范\scripts\product_doc_md_exporter_optimized.py", line 1324, in <module>
    main(hdx_file)
  File "D:\tmp\0825\三层图谱构建规范\scripts\product_doc_md_exporter_optimized.py", line 1270, in main
    exporter.export_all()
  File "D:\tmp\0825\三层图谱构建规范\scripts\product_doc_md_exporter_optimized.py", line 1029, in export_all
    root = self._parse_navi_xml()
           ^^^^^^^^^^^^^^^^^^^^^^
  File "D:\tmp\0825\三层图谱构建规范\scripts\product_doc_md_exporter_optimized.py", line 1044, in _parse_navi_xml
    raise FileNotFoundError(f"navi.xml 不存在: {self.navi_xml_path}")
FileNotFoundError: navi.xml 不存在: D:\tmp\0825\三层图谱构建规范\scripts\output\extracted_5GC toB 26.0.0 & UEG 21.12.2  产品文档 02\resources\navi.xml
