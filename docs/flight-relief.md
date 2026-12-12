# 1.9 飞行地形

标准版在「探索 → 航线 → 航图 → 地图视角 → 立体飞越」里提供随航向转动的倾斜卫星视图。飞机使用实际选择的机型和涂装，模型大小有上下限。机外镜头菜单与驾驶舱模拟选项都能打开「全程离线三维地形」，该选项只影响这两个视角。航图仍使用 Apple 地图，需联网加载。大陆审查构建不携带地形分卷和地理场区。

## 近地、远景和数据精度

- 收录范围内的 1,612 个场址各有一个 81 × 81 采样网格，步距 320 米，覆盖中心附近 25.6 × 25.6 千米。使用 [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) Terrarium 9 级数据双线性重采样。大范围场区按跑道端点留出平整区域，外围地形逐渐恢复起伏，按公开轮廓和示意模型叠加航站楼。跑道和机轮接地共用米制坐标。目录标高缺失或与场址中心九个采样的中位值相差至少 500 米时，模拟采用网格估计，机场资料仍保留原值。
- 离线全球地形来自 [NOAA NCEI ETOPO 2022](https://doi.org/10.25921/fd45-gt74) 的 60 角秒地表高程，海洋截平后按 3 × 3 平均到 0.05°。表面颜色参考 [NASA Earth Observatory Blue Marble 2004 年 7 月](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-map/) 合成影像。按 6° 分块，跨日期变更线循环，经纬度在两极处收敛。飞行时仅展开局部网格。长距离加速巡航扩大单次加载范围。地表细纹、植被色、明暗与雾化是渲染效果。山峰、海岸与高楼可能简化，离线画面不代表当前地貌或建筑现状。
- 起飞滑跑时预载地形。在线卫星影像就绪时，从约 145 米到 735 米逐步过渡到 Apple 影像。离线时保留机场附近的地形，随与跑道的距离和高度过渡到全球网格。巡航、进近、复飞和着陆沿用同一条航迹。各地在线影像的清晰度、年代、三维建筑覆盖和加载速度依赖 Apple 地图服务。未将第三方地图影像导出或打包。模型用于科普，无全球逐栋实景摄影测量或飞行导航能力。

## 复现与校验

应用已有打包数据。重建需 Python 3、NumPy、Pillow、curl，先生成 Blender 目录，再在仓库根目录运行以下命令。使用独立目录缓存地形瓦片。源文件可能更新。

```sh
p="$(mktemp -d)"
curl -fL 'https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif' -o "$p/elevation.tif"
curl -fL 'https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-base/july/world.200407.3x21600x10800.jpg' -o "$p/land.jpg"
python3 Build/prepare-flight-relief.py "$p" global
python3 Build/prepare-flight-relief.py "$p" fetch
python3 Build/prepare-flight-relief.py "$p" local
./Build/check-flight-relief.sh
```

数据访问日期为 2026-12-12。高程原始文件 SHA-256 为 `9d27d4b8ea8e76977e2988bca667d7c8fa68b927355feffcddd6b4875a7fd08e`，合成底色为 `dea8b4dc8a4f93f5f8bce0c8c85a508a178e7901e9ed8e6bf86e6ce7ef6d61e2`。详见 [来源署名](../NOTICE.md)。
