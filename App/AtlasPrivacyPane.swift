import SwiftUI

struct AtlasPrivacyPane: View {
    let favorites: AtlasFavorites
    @State private var confirmsClear = false

    var body: some View {
        List {
            Section("资料与权限") {
                Text("浏览图鉴无需注册或登录。应用不包含广告、跨应用追踪或运营方分析服务，也不会请求设备定位、相机、麦克风、通讯录或照片库权限。")
                Text("搜索在设备上执行。机场与客机收藏、自定义涂装、探索任务进度和播报偏好保存在设备上。应用提供本机收藏清除功能，设备备份由系统设置管理。")
            }
            Section("在线服务") {
                if DistributionPolicy.mapsAvailable {
                    Text("地图通过 Apple MapKit 请求当前显示区域的资料。选取机场使用目录中的机场资料。Apple 地图会按其隐私说明处理服务请求。")
                    Link("Apple 地图与隐私", destination: URL(string: "https://www.apple.com.cn/legal/privacy/data/zh-cn/apple-maps/")!)
                }
                if DistributionPolicy.mapsAvailable && !DistributionPolicy.isMainlandReview {
                    Text("境外机场的航空影像按地区通过 USGS、国土地理院、法国 IGN、西班牙 IGN、PDOK 或 swisstopo 加载。EOX 提供历史卫星影像。影像提供方会收到所显示区域的瓦片编号和访问所需的网络信息。")
                }
                if DistributionPolicy.liveFlightsAvailable {
                    Text("查询航班动态或历史记录时，机场或数据提供方会收到查询所需的机场、日期或方向，以及访问所需的网络信息。")
                    Text("在航线探索或航线模拟中主动读取观测时，NOAA 会收到两端机场代码，adsb.lol 可能收到资料中的航班呼号。服务提供方也会收到访问所需的网络信息。")
                }
                Text("点按外部资料链接时会打开相应网站，网站按其自身规则处理访问。")
            }
            Section("本机收藏") {
                Button("清除本机收藏", role: .destructive) { confirmsClear = true }
                    .disabled(favorites.airportIDs.isEmpty && favorites.aircraftIDs.isEmpty)
                    .accessibilityIdentifier("privacy-clear-favorites")
            }
            #if !MAINLAND_DISTRIBUTION
            Section("飞行地形与影像") {
                Text("机外和驾驶舱近地使用高程重建，航站楼与地表细节含示意。远景按可用性显示 Apple 地图卫星影像。离线地表参考历史卫星合成色，仅供科普。")
                Link("NASA Earth Observatory · Blue Marble 2004", destination: URL(string: "https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-map/")!)
                Link("NOAA NCEI · ETOPO 2022", destination: URL(string: "https://doi.org/10.25921/fd45-gt74")!)
                Link("Mapzen 地形与各数据提供方", destination: URL(string: "https://github.com/tilezen/joerd/blob/master/docs/attribution.md")!)
                DisclosureGroup("地形数据署名") {
                    Text("Mapzen · SRTM, GMTED2010 and 3DEP courtesy of USGS. ETOPO1 by NOAA. ArcticDEM from DigitalGlobe imagery, supported by NSF awards 1043681, 1559691 and 1542736. © Commonwealth of Australia (Geoscience Australia) 2017. © offene Daten Österreichs – DGM Österreich. Contains information licensed under the Open Government Licence – Canada. Produced using Copernicus data and information funded by the European Union – EU-DEM layers. INEGI, Continental relief, 2016. Copyright 2011 Crown copyright (c) Land Information New Zealand and the New Zealand Government. All rights reserved. © Kartverket. © Environment Agency copyright and/or database right 2015. All rights reserved.")
                        .font(.footnote)
                }
            }
            #endif
            if DistributionPolicy.privacyPolicyURL != nil || DistributionPolicy.supportURL != nil || DistributionPolicy.icpRecordNumber != nil {
                Section("政策与支持") {
                    if let link = DistributionPolicy.privacyPolicyURL { Link("隐私政策", destination: link) }
                    if let link = DistributionPolicy.supportURL { Link("联系与反馈", destination: link) }
                    if let number = DistributionPolicy.icpRecordNumber {
                        Link(number, destination: DistributionPolicy.icpLookupURL)
                            .accessibilityLabel("APP 备案号 \(number)")
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
        .accessibilityIdentifier("atlas-privacy")
        .alert("清除本机收藏？", isPresented: $confirmsClear) {
            Button("取消", role: .cancel) {}
            Button("清除", role: .destructive) { favorites.clear() }
        } message: {
            Text("此操作会删除当前设备上的机场及客机收藏。")
        }
    }
}
