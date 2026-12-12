# Blender 客机与机场资产

## 1.7 样板范围

| 类型 | 标识 | App 中的用法 |
| --- | --- | --- |
| 客机 | C919、A320neo、B737-8（737 MAX 8） | 在机型页切换精细模型，或在模拟飞行的机外镜头查看。航图沿用轻量模型。 |
| 机场 | 上海虹桥 SHA 2 座、北京大兴 PKX 1 座、新加坡樟宜 SIN 4 座 | 标准配置按建筑标识加载外部，机型与机场图鉴均可切换内部。 |
| 动画 | C919 从 SHA 18L 起飞，在 PKX 17L 着陆 | 独立工程前后各 432 帧，24 帧每秒。第 433 帧切到进近，省略巡航。 |

App 使用 RealityKit 渲染 USDZ，不依赖本机安装 Blender。飞机、航图和三维机场按当前模拟状态更新。航程时间经过压缩。动效展示通用客机的操作次序，不能推算特定航班性能或用于导航。工程演示和 App 的自选航线、涂装、跑道可以不同。

## 从仓库生成

在仓库根目录执行。单独建立虚拟环境，指定空的输出目录。视频需要本机有 ffmpeg。只要工程与模型时可以去掉 `--preview`、`--render` 和 `--movie`。

```sh
python3.13 -m venv /tmp/atlas-blender-env
source /tmp/atlas-blender-env/bin/activate
python -m pip install 'bpy==5.2.5' 'Shapely>=2.1,<3'
out="$(mktemp -d)"
python Build/blender-airport.py SHA PKX SIN --output "$out" --render
python Build/blender-aircraft.py --output "$out" --preview
python Build/blender-flight.py --output "$out" --aircraft C919 --departure SHA 18L/36R --arrival PKX 17L/35R --render --movie
```

- 每个机场的 `.blend` 可按集合查看场地、跑道、滑行道、建筑与候机区。场址原点使用机场参考点。Blender 中 X 向东、Y 向北、Z 向上，导出的 USDZ 和 GLB 使用 X 向东、Y 向上、Z 向南。单位为米。航站楼分件使用建筑平面包围盒中心为局部原点，在 App 中按各场景的米制比例挂载。
- 每个机型的 `.blend` 包含独立机翼、襟翼、扰流板、发动机、风扇、起落架、机身、客舱和驾驶舱等节点。导出前将模型转成 -X 向前、+Y 向上、+Z 向左。默认内饰层适合俯看，近看时显示 `Interior` 和 `CabinLiner`，隐藏 `CabinRoof`。后者与内衬有重叠。USDZ 导出时生成专用的 `FuselageSection` 网格，便于独立切换机身剖面。
- 起降动画脚本将三个工程需要的集合附加到同一文件。生成的视频为无声 Workbench 快速预览。配音演示是另行混音的版本，不嵌入 App。

## 资源与验证

在输出目录检查静帧、分件和同名 JSON 后，按以下映射更新 `App/Resources`。保留原始标识。新增机型应同时更新 `BlenderResources.aircraftName`、轮胎接地点和资源测试。新增机场需检查场址坐标、重复建筑及跑道冲突，核对内部视点与外壳对齐情况。

| 导出 | 随包文件 |
| --- | --- |
| `<机型>.usdz` | `BlenderAircraft-<机型>.usdz` |
| `Shells/<机场>-<建筑>.usdz` | `BlenderSite-<机场>-<建筑>.usdz` |
| `Interiors/<机场>-<建筑>.usdz` | `BlenderSite-Inside-<机场>-<建筑>.usdz` |
| `BlenderSite-Bays.json` | 原名复制，含局部观察点 |

```sh
xcrun swiftc -parse-as-library Build/Checks/BlenderAssetChecks.swift -o /tmp/atlas-asset-checks
/tmp/atlas-asset-checks
```

标准版在分件缺失或比例异常时回退到原有模型。大陆审查配置排除所有 `BlenderSite-*` 场址资产。归档后使用 `Build/verify-device-product.sh` 逐项检查包内文件。

## 数据来源与精度

机场布局取自项目收录的 OurAirports、© OpenStreetMap contributors 和 Overture Maps Foundation 等公开数据。完整来源、授权条款和署名见 [NOTICE](../NOTICE.md)。脚本在本地投影坐标、去重、剔除与跑道冲突的附属建筑轮廓，再生成体块和表面。航站楼的屋顶、立面、缺失高度、室内和设施均含示意设计。飞机采用图鉴机长和翼展参数，机体曲面、机械结构和客舱布局由脚本绘制。座位数量和舷窗布置不对应任何指定航司的真实客舱配置。其他机型与机场沿用图鉴原有模型。
