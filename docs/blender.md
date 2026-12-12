# Blender 客机与机场资产

## 1.8 的建模范围

标准版包含 1,431 个场址的 3,396 组建筑外形与室内几何，覆盖[目标清单](airport-coverage.md)中的 1,382 座机场和额外 49 个场址。3,338 个候机区设置了近看视点。狭长连接通道只放置地坪、护栏等适合该空间的分件。上海虹桥、北京大兴、新加坡樟宜保留前一版七座精细样板，北京首都、福州长乐、伦敦希思罗的代表航站楼有单独设计的屋面和候机区。

| 制造商 | 随包机型 |
| --- | --- |
| 空客 | A220-300、A319、A320ceo、A320neo、A321ceo、A321neo、A330-200/300/900、A350-900/900ULR/1000、A380-800 |
| 波音 | 737-700/800/900ER、737 MAX 8/9、747-400/8I、757-200、767-300ER、777-200ER/300ER、787-8/9/10 |
| 中国商飞 | C919 |

App 使用 RealityKit 渲染 USDZ，不依赖本机安装 Blender。飞机、航图和三维机场按当前模拟状态更新。航程时间经过压缩。动效展示通用客机的操作次序，不能推算特定航班性能或用于导航。工程演示和 App 的自选航线、涂装、跑道可以不同。

## 从仓库生成

在仓库根目录执行。单独建立虚拟环境，指定空的输出目录。视频需要本机有 ffmpeg。只要工程与模型时可以去掉 `--render` 和 `--movie`。

```sh
python3.13 -m venv /tmp/atlas-blender-env
source /tmp/atlas-blender-env/bin/activate
python -m pip install 'bpy==5.2.5' 'Shapely>=2.1,<3'
out="$(mktemp -d)"
python Build/blender-batch-airports.py --output "$out/机场" --templates-only
python Build/illustrate-terminals.py "$out/机场"
python Build/blender-batch-airports.py --output "$out/机场"
python Build/blender-aircraft.py --output "$out/客机"
python Build/blender-aircraft.py --output "$out/客机" --verify-only
python Build/package-blender.py "$out"
python Build/blender-flight.py --output "$out/起降" --airport-root "$out/机场" --aircraft-root "$out/客机" \
  --aircraft a380-800 --departure PEK 01 --arrival LHR 09R --render --movie
```

- 每个机场的 `.blend` 可按集合查看场地、跑道、滑行道、建筑与候机区。场址原点使用机场参考点。Blender 中 X 向东、Y 向北、Z 向上，导出的 USDZ 和 GLB 使用 X 向东、Y 向上、Z 向南。单位为米。航站楼分件使用建筑平面包围盒中心为局部原点，在 App 中按各场景的米制比例挂载。
- 每个机型的 `.blend` 包含独立机翼、襟翼、扰流板、发动机、风扇、起落架、机身、客舱和驾驶舱等节点。导出前将模型转成 -X 向前、+Y 向上、+Z 向左。默认内饰层适合俯看，近看时显示 `Interior` 和 `CabinLiner`，隐藏 `CabinRoof`。后者与内衬有重叠。USDZ 导出时生成专用的 `FuselageSection` 网格，便于独立切换机身剖面。
- 起降动画脚本将三个工程需要的集合附加到同一文件。生成的视频为无声 Workbench 快速预览。配音演示是另行混音的版本，不嵌入 App。

## 资源与验证

运行 `Build/package-blender.py` 会替换工作区里的模型包。打包前检查原始工程、模型配对、尺寸、重复标识、座舱及候机区入口。每个 USDZ 独立压缩，按 24 MiB 分卷。App 从索引读取偏移、长度和 SHA-256，按需解压到系统缓存，只对当前机型和机场加载模型。更换模型后由内容摘要区分缓存。

- `BlenderAircraft-Index.json` 记录机型、客舱视点、机轮位置和资源。飞行图标采用轻量模型，近地机外镜头使用精细分件。
- `BlenderSite-Index.json` 对应航站楼外壳、内部、尺寸及视点。建筑按机场 ID 和建筑 ID 配对，不依赖 IATA 三字码。
- `BlenderSite-Layout.json`、`BlenderSite-Runways.json` 与 `BlenderSite-Directory.json` 提供新增轮廓、来源分类、跑道及机场条目。公共资料和教学示意分开保存于 `Build/Catalogs`。
- `Build/check-blender.sh` 先用 App 的 Swift 代码解码、合并及投影全部场址，再通过 RealityKit 实际导入每组 USDZ，检查比例和候机区视点。该测试不等于人工逐场核对实景。

标准版在分件缺失或比例异常时回退到原有模型。大陆审查配置排除所有 `BlenderSite-*` 场址资产。归档后使用 `Build/verify-device-product.sh` 逐项检查包内文件。

## 数据来源与精度

机场布局取自项目收录的 OurAirports、© OpenStreetMap contributors 和 Overture Maps Foundation 等公开数据。完整来源、授权条款和署名见 [NOTICE](../NOTICE.md)。脚本在本地投影坐标、去重、剔除与跑道冲突的附属建筑轮廓，再生成体块和表面。航站楼的屋顶、立面、缺失高度、室内和设施均含示意设计。飞机采用图鉴机长和翼展参数，机体曲面、机械结构和客舱布局由脚本绘制。座位数量和舷窗布置不对应任何指定航司的真实客舱配置。其他机型与机场沿用图鉴原有模型。
