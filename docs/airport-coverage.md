# 民航图鉴 1.8 机场覆盖与模型依据

资料核对日为 2026 年 12 月 12 日。目标是中国大陆有运输机场使用许可的机场、港澳台民用机场，以及本版图鉴已收录的其他大型机场。读者可在「机场覆盖与来源.csv」中按机场代码查询依据。

| 分组 | 目标机场 | 有航站楼标注 | 建筑用途推定 | 布局示意 |
| --- | ---: | ---: | ---: | ---: |
| 中国大陆 | 272 | 267 | 2 | 3 |
| 中国香港 | 1 | 1 | 0 | 0 |
| 中国澳门 | 1 | 1 | 0 | 0 |
| 中国台湾 | 17 | 17 | 0 | 0 |
| 国外大型机场 | 1,091 | 1,078 | 0 | 13 |
| 合计 | 1,382 | 1,364 | 2 | 16 |

按机场统计时，有一处符合条件的航站楼轮廓即计入覆盖。机场可能有多个航站楼、一栋楼也可能分成多块轮廓。公开图层主要提供轮廓，建筑高度、屋顶、立面、内部分层、座椅与动线均可能按模板生成。模型仅供科普展示，不能用于导航、施工或运行。机场入选清单也不保证当前有定期航班。

## 机场范围怎么确定

- **中国大陆**。依据民航局 [2025 年全国民用运输机场生产统计公报](https://www.caac.gov.cn/XXGK/XXGK/TJSJ/202602/t20260226_230119.html)及其[排名附件](https://www.caac.gov.cn/XXGK/XXGK/TJSJ/202602/P020260226360830390937.xlsx)。第 6 至 273 行列出 268 场，第 274 行附注补入铜仁德江和蚌埠滕湖两场。2026 年另核实[巴音郭楞轮台机场](https://xj.caac.gov.cn/XJ_DQYW/202606/t20260630_231173.html)和[乐山机场](https://www.leshan.gov.cn/lsswszf/bmdt/90053490/874332769857669.html)获得使用许可。272 是这次按年报及增补核出的数目，2026 年全年结果仍以民航局后续公报为准。三沙永兴机场按年报纳入大陆组，保持目录内部标识 XP-0003。迁建机场沿用机场 ID，名称按现目录展示。
- **港澳台**。香港国际机场 HKG、澳门国际机场 MFM 分列。台湾按[机场分布](https://www.caa.gov.tw/Article.aspx?a=982&lang=1)、[航空站简介](https://www.caa.gov.tw/Article.aspx?a=532&lang=1)及[台东航空站列示的 17 站](https://www.tta.gov.tw/Child/StaticPage/Installation02)核对。补入七美 CMJ、绿岛 GNI、恒春 HCN、望安 WOT。机场与跑道基础资料来自 [OurAirports 公共领域数据](https://ourairports.com/data/)的项目快照。七美跑道采用[公开中心线](https://www.openstreetmap.org/way/171006073)。[七美](https://www.mkport.gov.tw/Qimei/Schedule/FixFlight.aspx)、[绿岛](https://www.tta.gov.tw/Green/flight/period)、[望安](https://www.mkport.gov.tw/wangan/schedule/fixflight.aspx)的定期航班标记另据机场公布的班表更正。
- **国外大型机场**。按应用「全球大型机场」筛选值 `large_airport` 纳入 1,093 条，去掉埃德蒙顿 YEG 的重复记录 CA-1291 和坐标不符的占位记录 CA-1292，实际 1,091 场。该范围以本版目录为限，含少数无定期服务、暂停运营或开航筹备中的场址。以 [ACI World 2025 年旅客吞吐量榜](https://aci.aero/resources/busiest-airports-in-the-world/)另行抽核，全球前 20 个枢纽均有航站楼标注。
- **界面与统计**。按国内和全球大型两类可检索全部 1,382 场。地球默认民航分类中包含 1,364 场，另 18 场属于开航筹备或缺少定期服务标记的场址。全球缩放级别仅显示精选地点，放大才会根据可见范围加载附近机场。民航分类数与航站楼标注数恰好相同，两项依据不同。

## 轮廓、推定和缺口

原有机场场址与建筑图层覆盖 288 场，共 688 条航站楼轮廓。新增图层覆盖 1,078 场、2,645 条轮廓，含下述两处真实建筑的用途推定。原图层和新增图层共 3,333 条。批量建模去除 8 处重叠轮廓，再补 16 个示意航站楼，目标范围内共 3,341 组内外模型。另有 49 处原目录场址随批次建模，单列在「App建模明细.csv」，不加入上述覆盖率。

1. **公开图层标注**。优先保留原有场址和建筑目录中的 `terminal` 面。对未覆盖场址，按 OpenStreetMap 的 `aeroway=terminal` 选取候选，筛除明显非客运、已停用、私用或施工记录。候选外包框中心须在机场 3,800 米内，且至最近机场的距离不得超过至次近机场距离的 80%。外轮廓简化约半米，忽略内孔。面积限约 90 至 1,500,000 平方米，最小短边 5 米。重复覆盖比例达到 65% 的较小面跳过。11 处与新增轮廓重合超过 80% 的已有普通建筑通过 `replaceIDs` 移除。比隆和帕尔杜比采保留具有明确机场名称、官网及航站楼标签的混合用途建筑。望安单独采用[标注为「望安航空站」的建筑](https://www.openstreetmap.org/way/495297663)。上述检查能证明存在相关图层记录，无法逐栋确认最新用途和运营状态。
2. **真实建筑、用途推定**。亳州 BZJ 的[建筑](https://www.openstreetmap.org/way/1218823976)距[机坪](https://www.openstreetmap.org/way/1218823977)约 9 米，结合[民航华东局资料](https://www.caac.gov.cn/PHONE/GLJ_PHONE/HDGLJ/HD_XWZX/202507/t20250731_228151.html)推定。绥芬河东宁 HSF 的[建筑](https://www.openstreetmap.org/way/984792745)距[机坪](https://www.openstreetmap.org/way/984792747)约 8 米，参考[国家发展改革委批复](https://www.ndrc.gov.cn/xxgk/zcfb/pifu/201701/t20170112_1316249.html)。项目总建筑面积和地面投影面积可能不同。两场均保留原建筑 ID 并标记 `inferred`，需要后续核对。
3. **布局示意**。大陆朔州滋润 SZH、昭通昭阳 ZAT、巴音郭楞轮台 ZWLT 缺乏可确认的航站楼轮廓。朔州有自动提取的建筑与跑道重叠，昭通须区分新旧场址，轮台只有机坪等资料。国外 AAC、ADJ、DZA、HSS、HWR、ISL、KSA、LBV、MQF、MWZ、OSM、RSI、SUV 同样保留缺口，其中 ISL 和 MQF 的候选标有停用，LBV 仅有屋盖标注。这里的 OSM 是摩苏尔机场代码。16 场都另用沿跑道方向放置的模板，并标明 `illustrative`。对应清单列为 `missing`，便于有资料后替换。

## 跑道与机坪

每个目标机场至少有一条带中心点和真方位的跑道记录。2,008 条跑道类记录中 1,995 条具备这两项信息，另有 11 个机场的 13 条副跑道、短场地或直升机坪等还缺位置或方位，见「跑道定位待核.csv」。不推测其精确坐标。

- 补充跑道按机场整组优先加载，覆盖 311 场 373 条。325 条带 OpenStreetMap 来源编号，同机场原有完整记录一并保留。匹配时综合编号、原位置、长度和航向。纵轴端点用于计算中心点与真方位，分段跑道保留各来源编号。长度、宽度优先取原目录、地图标注或项目批复，浦那 PNQ 长度按中心线估算。调整了悉尼西部 WSI 和琅勃拉邦 LPQ 的位置或轴向等问题。阆中尺寸参照[国家发展改革委批复](https://www.ndrc.gov.cn/fggz/zcssfz/zdgc/201908/t20190813_1146181.html)。其余项目链接收录在跑道文件的 `source.references`。
- 轮台补入 2 个机坪和 2 段滑行道，昭通补入 20 段滑行道，曲线节点按公开数据保留。朔州的公开源缺少可用的机坪或滑行道图层，暂不补造。轮台跑道长宽参照[新疆发展改革委项目资料](https://xjdrc.xinjiang.gov.cn/xjfgw/c108394/202203/5a7f215153074715b3a2a5f910d797cf.shtml)。
- 以可定位跑道矩形核对航站楼轮廓和示意。未标宽度的跑道在检查时暂按 40 米计，不写回源尺寸。没有发现相交面积达到 2 平方米的情况。这项几何检查无法证明模型与现场完全一致。

## 数据字典与复核

`Build/Catalogs/airport-coverage.csv` 为 UTF-8 机器清单。带中文文件名的导出版含 UTF-8 BOM，以便直接打开。

| 字段 | 含义 |
| --- | --- |
| `id`、`iata`、`icao` | 图鉴内部主键与公开代码，内部主键不总是 IATA 代码 |
| `scope`、`countryCode` | 分组 CN、HK、MO、TW、INTL，原目录区域代码单独保留 |
| `exclude`、`exclude_reason` | 1 表示仅留档，打包时仅取 0 |
| `status` | verified 表示标签或名称匹配，inferred 表示用途推定，missing 表示轮廓待补，exclude 表示排除 |
| `terminal_count`、`terminal_ids` | 轮廓原始计数和以竖线分隔的 ID，含用途推定，不含布局示意，在 Blender 重叠去除之前统计 |
| `base_terminal_count`、`supplemental_terminal_count` | 原始图层和补充图层各自的轮廓数 |
| `evidence`、`note` | 原目录 existing、航站楼标签 osm_aeroway、航空站名称 station_name、机坪邻近 apron_proximity 及待核说明 |
| `caac_name`、`aci_2025_top20` | 民航局年报原名及 ACI 2025 年全球客流前 20 标记 |
| `runway_count`、`mapped_runway_count`、`unmapped_runways` | 跑道类记录数、具备中心点及方位的记录数、其余记录的编号 |

在仓库根目录用 Python 3 离线重建清单，基础流程只使用标准库。复核 XLSX 需要前述 2025 年排名附件，脚本校验文件 SHA-256、排名和附注。几何复核及从 Overpass 数据重建新增航站楼轮廓需 Shapely 2。

```sh
python3 Build/airport-coverage.py
python3 Build/airport-coverage.py --caac-xlsx /path/to/P020260226360830390937.xlsx --check-geometry --export /path/to/清单
```

`airport-source-queries.json` 保存公开查询、各批时间、条目数和原始响应 SHA-256。命中数据会随地图更新。离线重建使用随项目保存的补充图层。若要更新航站楼数据，将 `terminal` 和 `dom` 查询结果按原名保存为同一目录下的 `terminal.json` 与 `dom.json`，再运行 `python3 Build/airport-coverage.py --osm-json /path/to/terminal.json`。更换快照后须重新审核用途、缺口、示意清单以及批量模型映射。

## 数据署名

新增地图轮廓及跑道数据由 [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) 提供，按 [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供相应衍生数据库。航站楼和场面记录带来源链接，跑道记录可按 `osmWayID` 或 `osmWayIDs` 查询原始图元。原有建筑目录还含 [Overture Maps Foundation](https://docs.overturemaps.org/attribution/) Buildings 2026-11-18.0 和 [Qian Shi 等的东亚建筑数据](https://doi.org/10.5281/zenodo.8174931)（CC BY 4.0）。署名与许可一并保留。本文统计对应国际测试构建，内地分发构建的资源范围另按发行策略控制。
