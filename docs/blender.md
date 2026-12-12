# Blender 客机与机场资产

## 1.9 的建模范围

标准版收录 **1,612 个机场场址、3,576 组建筑内外模型和 49 款客机**。App 用 RealityKit 渲染按需解压的 USDZ，设备无需安装 Blender。可编辑的 `.blend` 工程单独生成，场景单位均为米。

### 机场

| 范围 | 场址 | 建筑内外模型组数 | 室内近看视点 |
| --- | ---: | ---: | ---: |
| 大陆运输机场 273 座、港澳台机场 19 座、国外大型机场 1,091 座 | 1,383 | 3,341 | 3,283 |
| 大陆固定翼通用机场 | 229 | 235 | 235 |
| 合计 | 1,612 | 3,576 | 3,518 |

每个场址至少有一个可以近看的候机区或通航服务室。其余 58 组建筑是狭长连接廊，保留了地坪、护栏等构件。在三维模型中选择单栋建筑，可以分别查看屋面、立面、入口、梁柱、楼板和室内陈设。

主要清单中有 16 个场址采用示意布局，另有两处根据公开建筑推定用途。固定翼通用机场中有 180 座使用示意服务室。直升机场、水上机场未计入模型覆盖数。各组范围、轮廓来源和缺口详见[机场覆盖与模型依据](airport-coverage.md)。

### 客机

| 制造商 | 数量 | 随包机型 |
| --- | ---: | --- |
| 空客 | 22 | A220-100/300、A318、A319、A319neo、A320ceo/neo、A321ceo/neo/LR/XLR、A330-200/300/800/900、A340-300/500/600、A350-900/900ULR/1000、A380-800 |
| 波音 | 25 | 737-300/400/500/600/700/800/900ER、737 MAX 7/8/9/10、747-400/8I、757-200/300、767-200ER/300ER/400ER、777-200ER/200LR/300/300ER、787-8/9/10 |
| 中国商飞 | 1 | C919 |
| 巴西航空工业 | 1 | E195-E2 |

每款客机可查看外形、驾驶舱、客舱和下层货舱，支持透视、剖视与拆分。A380 和两款 747 区分主层与上层，合计 52 个过道视点。模型取图鉴中第一套客舱布局，切换涂装不改变排座。其他座舱配置沿用图鉴的分件模型。

- A340 采用单层四发布局。中央机身起落架有独立节点 `CenterGear`，-300 型为一根轮轴，-500 和 -600 型为两根。A380 和 747 的两组机身起落架使用 `BodyGearL` 和 `BodyGearR`。四发机型另有外侧短舱及风扇节点。
- 选择 `LowerHold` 可查看地板横梁、装载区及行李或集装箱。A321LR 与 A321XLR 用青色体块示意附加中央油箱和整体式后部中央油箱，便于比较两种设计的空间占用。
- 航图小图标采用轻量模型。机外跟拍及「立体飞越」视图可使用同一套精细外形，移除内饰与剖视层，以轮组、风扇、襟翼和扰流板的独立节点呈现起降变化。时间和动作经过简化，不能据此推算具体机型性能或用于导航。

## 从仓库生成

在 macOS 上从仓库根目录执行。需要 Python 3.13、Xcode 命令行工具及 `usdchecker`、`usdcat`。请先确认 Git 工作区状态，示意图层脚本会更新 `Build/Catalogs`，打包会替换 `App/Resources` 下的模型包和索引。使用新目录可保留上一版的可编辑工程。

```sh
python3.13 -m venv /tmp/atlas-blender-env
source /tmp/atlas-blender-env/bin/activate
python -m pip install 'bpy==5.2.5' 'Shapely>=2.1,<3'
out="$(mktemp -d)"
python Build/blender-batch-airports.py --output "$out/机场" --templates-only
python Build/illustrate-terminals.py "$out/机场"
python Build/illustrate-general-airports.py
python Build/blender-batch-airports.py --output "$out/机场"
python Build/blender-aircraft.py --output "$out/客机"
python Build/blender-aircraft.py --output "$out/客机" --verify-only
python Build/package-blender.py "$out"
./Build/check-blender.sh
python Build/check-data.py
python Build/prepare-mainland-catalog.py --check
```

`illustrate-terminals.py` 按跑道和模板生成缺失的航站楼布局，`illustrate-general-airports.py` 单独生成通航服务室示意图层。机场脚本可从 `Reports` 中的签名和现存文件判断是否需要重建。修改脚本或输入后请重新运行批处理，再运行打包与校验。

下列命令可选。第一条用 Blender 渲染机外、剖视和客舱图片。第二条组装北京首都至伦敦希思罗的起降演示，检查跑道中心线和机轮接地。只需可编辑工程时可省略 `--render --movie`。视频使用 Workbench 和 ffmpeg 输出，无声，独立于 App 的实时模拟和广播。

```sh
python Build/blender-aircraft.py --output "$out/客机" --type A340-600 --type A321XLR --render-only
python Build/blender-flight.py --output "$out/起降" --airport-root "$out/机场" --aircraft-root "$out/客机" \
  --aircraft a340-600 --departure PEK 01 --arrival LHR 09R --render --movie
```

## 工程、资源与验证

- 每个机场的 `.blend` 可按集合查看场地、跑道、滑行道、建筑与室内。场址原点使用机场参考点。Blender 中 X 向东、Y 向北、Z 向上。导出的 USDZ 和 GLB 使用 X 向东、Y 向上、Z 向南。航站楼以平面包围盒中心为局部原点，按各场景的米制比例挂载。打包后可按 `清单/App建模明细.csv` 的机场 ID 查找工程。
- 每个机型的 `.blend` 保留机身、机翼、发动机、起落架、驾驶舱、客舱和货舱等独立节点。导出时转换为 -X 向前、+Y 向上、+Z 向左。俯视用 `CabinRoof` 表示行李架，近看时隐藏它，显示 `Interior` 和 `CabinLiner`。USDZ 另外生成可独立切换的机身剖面 `FuselageSection`。
- `blender-aircraft.py --verify-only` 校验 USDZ 的 ARKit 兼容性、节点、尺寸和坐标轴，再打开保存的 Blender 工程检查轮组接地、襟翼和扰流板铰线、货舱高度以及各层过道视线。
- `package-blender.py` 检查模型配对、重复标识、座舱及候机区入口，再将各 USDZ 独立压缩、按 24 MiB 分卷。App 从索引读取偏移、长度和 SHA-256，按需解压到系统缓存。更换模型后由内容摘要区分缓存。
- `BlenderAircraft-Index.json` 记录机型、客舱视点、机轮位置和资源。`BlenderSite-Index.json` 按机场 ID 与建筑 ID 配对外壳、内部、尺寸及视点。`BlenderSite-Layout.json`、`BlenderSite-Runways.json` 与 `BlenderSite-Directory.json` 提供轮廓、来源分类、跑道及机场条目。
- `Build/check-blender.sh` 使用 App 的 Swift 代码解码、合并并投影场址，再通过 RealityKit 导入 USDZ 检查模型比例、必需分件和近看视点。自动化校验只覆盖几何与文件一致性，逐栋实景精度仍需对照公开资料复核。

标准版在分件缺失或比例异常时回退到原有模型。大陆审查配置排除所有 `BlenderSite-*` 场址资产。归档后使用 `Build/verify-device-product.sh` 检查包内文件。

## 数据来源与精度

机场布局取自 OurAirports、© OpenStreetMap contributors 和 Overture Maps Foundation 等公开数据。来源、授权条款与署名见 [NOTICE](../NOTICE.md)。脚本在本地投影坐标中去重、剔除与跑道冲突的附属建筑轮廓，再生成体块和表面。屋顶、立面、缺失高度、室内与设施均含示意设计。

飞机采用图鉴收录的机长和翼展，详见[机型档案与来源](../App/AdditionalAircraftCatalog.swift)、[波音机场规划手册](https://www.boeing.com/commercial/airports/plan-manuals)和[空客 A321XLR 设计说明](https://mediaassets.airbus.com/pm_38_783_783363-wsxt73f9tl.pdf?fileName=a321xlr-whitepaper-2026.pdf)。机身曲面、机械结构、座位、货舱和涂装由脚本示意绘制，不能据此确定某一航班的实际布局。历史机型、展示机与历史配色仅供图鉴比较。

## 1.8 历史范围

1.8 标准版覆盖主要清单的 1,382 座机场和另外 49 个场址，共 1,431 场、3,396 组建筑内外模型、3,338 个候机区近看视点。上海虹桥、北京大兴、新加坡樟宜保留七座精细样板，北京首都、福州长乐和伦敦希思罗的代表航站楼有单独设计的屋面与候机区。

当时随包的 28 款 Blender 客机包括 13 款空客、14 款波音和 C919。1.9 新增 9 款空客、11 款波音，并为原目录的 E195-E2 补充 Blender 分件。
