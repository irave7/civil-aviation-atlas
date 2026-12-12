import Foundation

enum AircraftLiveryOperatorCatalog {
    static let entries: [AircraftLivery] = AircraftLiveryChinaCatalog.entries + current + examples

    private static let current: [AircraftLivery] = [
        standard("cathay-pacific", "国泰航空", category: .domestic,
                 aircraft: ["a321neo", "a330-300", "a350-900", "a350-1000", "b777-300er"],
                 palette: .init(body: 0xF1F3F2, primary: 0x00615F, accent: 0x9BB6AF, pattern: .tailSweep),
                 source: AtlasSource(title: "国泰航空 · 2025 年报与机队", url: "https://www.cathaypacific.com/content/dam/cx/about-us/investor-relations/interim-annual-reports/en/2025_cx_annual_report_en.pdf")),
        standard("singapore-airlines", "新加坡航空",
                 aircraft: ["a350-900", "a350-900ulr", "a380-800", "b777-300er", "b787-10", "b737-max8"],
                 palette: .init(body: 0xFAFAF8, primary: 0x12244F, accent: 0xE7A935, pattern: .lowStripe),
                 source: AtlasSource(title: "新加坡航空 · 客机与各机型座位图", url: "https://agent360.singaporeair.com/en_UK/sg/product-services")),
        standard("lufthansa", "汉莎航空",
                 aircraft: ["a340-300", "a319", "a320ceo", "a320neo", "a321ceo", "a321neo", "a330-300", "a350-900", "a350-1000", "a380-800", "b747-400", "b747-8i", "b787-9"],
                 palette: .init(body: 0xF6F7F5, primary: 0x142B4A, accent: 0xDDE5E8, pattern: .tailSweep),
                 source: AtlasSource(title: "汉莎航空 · 客机机队", url: "https://www.lufthansa.com/de/en/seat-maps")),
        standard("united-airlines", "美国联合航空",
                 aircraft: ["a319", "a320ceo", "a321neo", "b737-700", "b737-800", "b737-900er", "b737-max8", "b737-max9", "b757-200", "b767-300er", "b777-200er", "b777-300er", "b787-8", "b787-9", "b787-10"],
                 palette: .init(body: 0xF6F6F8, primary: 0x143E8C, accent: 0x369ADB, pattern: .ribbon),
                 source: AtlasSource(title: "美国联合航空 · 2025 年报主线机队", url: "https://ir.united.com/static-files/6037ca53-cfcd-44db-8f9c-6df6b3f91ab7")),
        standard("delta-air-lines", "达美航空",
                 aircraft: ["a220-100", "b757-300", "b767-400er", "a220-300", "a319", "a320ceo", "a321ceo", "a321neo", "a330-200", "a330-300", "a330-900", "a350-900", "b737-800", "b737-900er", "b757-200", "b767-300er"],
                 palette: .init(body: 0xF8F9F8, primary: 0x142448, accent: 0xCF1639, pattern: .wideBelly),
                 source: AtlasSource(title: "达美航空 · 客机机队", url: "https://www.delta.com/intl/en/aircraft/overview")),
        standard("all-nippon-airways", "全日空",
                 aircraft: ["a320neo", "a321ceo", "a321neo", "b737-800", "b767-300er", "b777-300er", "b787-8", "b787-9", "b787-10"],
                 palette: .init(body: 0xF6F8F8, primary: 0x163B96, accent: 0x21ABDA, pattern: .lowStripe),
                 source: AtlasSource(title: "全日空 · 机队及运营机型", url: "https://www.ana.co.jp/group/investors/data/kessan/pdf/2025_07_1.pdf")),
        standard("klm", "荷兰皇家航空",
                 aircraft: ["a321neo", "a330-200", "a330-300", "b737-700", "b737-800", "b777-200er", "b777-300er", "b787-9", "b787-10", "e195-e2"],
                 palette: .init(body: 0x4CB4E1, primary: 0x45A7E5, accent: 0xF9FBFC, pattern: .wideBelly),
                 source: AtlasSource(title: "荷兰皇家航空 · 官方机队", url: "https://www.klm.com/information/travel-class-extra-options/aircraft-types")),
        standard("emirates", "阿联酋航空",
                 aircraft: ["b777-200lr", "a350-900", "a380-800", "b777-300er"],
                 palette: .init(body: 0xF9F8F6, primary: 0xCC2035, accent: 0x147749, pattern: .tailSweep),
                 source: AtlasSource(title: "阿联酋航空 · 官方机队和机身外观", url: "https://www.emirates.com/us/english/experience/our-fleet/")),
        standard("southwest-heart", "美国西南航空", name: "爱心标准涂装",
                 aircraft: ["b737-700", "b737-800", "b737-max8"],
                 palette: .init(body: 0x1E459D, primary: 0xDA2331, accent: 0xF7B61D, pattern: .fullBody),
                 source: AtlasSource(title: "美国西南航空档案 · Heart 涂装", url: "https://history.southwest.com/our-stories/our-heart-livery/")),
        standard("qantas", "澳洲航空",
                 aircraft: ["a321xlr", "a330-200", "a330-300", "a380-800", "b737-800", "b787-9"],
                 palette: .init(body: 0xF9F7F4, primary: 0xCF192D, accent: 0xFAF6F3, pattern: .tailSweep),
                 source: AtlasSource(title: "澳洲航空 · 机队与更新计划", url: "https://www.qantas.com/en-us/onboard/fleet/new-fleet"))
    ]

    // Historical or demonstrator colour studies are not current schedule claims.
    private static let examples: [AircraftLivery] = [
        standard("air-france-a318", "法国航空", name: "历史配色", aircraft: ["a318"],
                 palette: .init(body: 0xFAFBFA, primary: 0x163474, accent: 0xCB293F, pattern: .tailSweep),
                 source: AtlasSource(title: "EADS · 2003 年 A318 交付记录", url: "https://www.airbus.com/sites/default/files/2021-07/eads-annual-review-2003.pdf")),
        standard("china-southern-a319neo", "中国南方航空", category: .domestic, aircraft: ["a319neo"],
                 palette: .init(body: 0xF8FAFB, primary: 0x1265A0, accent: 0xDD3148, pattern: .lowStripe),
                 source: AtlasSource(title: "中国民航局 · 南航高高原 A319neo", url: "https://www.caac.gov.cn/PHONE/GLJ_PHONE/ZNGLJ/ZN_XXGK/ZN_HYDT/202203/t20220301_212054.html")),
        standard("tap-portugal-lr", "葡萄牙航空", aircraft: ["a321lr"],
                 palette: .init(body: 0xF6F8F6, primary: 0x7EB932, accent: 0xCF1D32, pattern: .ribbon),
                 source: AtlasSource(title: "空中客车 · 葡萄牙航空首架 A321LR 交付", url: "https://www.airbus.com/en/newsroom/press-releases/2019-04-tap-air-portugal-takes-delivery-of-its-first-a321lr")),
        standard("kuwait-a330neo", "科威特航空", aircraft: ["a330-800"],
                 palette: .init(body: 0xF2F6F9, primary: 0x163561, accent: 0x4AA4CB, pattern: .tailSweep),
                 source: AtlasSource(title: "空中客车 · 首批 A330-800 交付科威特航空", url: "https://www.airbus.com/en/newsroom/press-releases/2020-10-kuwait-airways-takes-delivery-of-its-first-two-a330neos")),
        standard("singapore-a345", "新加坡航空", name: "历史配色", aircraft: ["a340-500"],
                 palette: .init(body: 0xFAFAF8, primary: 0x12244F, accent: 0xE7A935, pattern: .lowStripe),
                 source: AtlasSource(title: "空中客车 · 新加坡航空 A340-500 的远程航线", url: "https://www.airbus.com/en/newsroom/news/2016-03-continuing-a-long-and-successful-relationship-singapore-airlines-receives-its")),
        standard("lufthansa-a346", "汉莎航空", name: "历史配色", aircraft: ["a340-600"],
                 palette: .init(body: 0xF6F7F5, primary: 0x142B4A, accent: 0xDDE5E8, pattern: .tailSweep),
                 source: AtlasSource(title: "汉莎航空集团 · A340-600 退役纪念", url: "https://newsroom.lufthansagroup.com/en/lufthansa-bids-farewell-to-its-last-airbus-a340-600-and-continues-its-fleet-renewal/")),
        standard("malaysia-classic", "马来西亚航空", name: "历史配色", aircraft: ["b737-300", "b737-400", "b737-500"],
                 palette: .init(body: 0xF9FBFB, primary: 0x184A85, accent: 0xDE2D42, pattern: .lowStripe),
                 source: AtlasSource(title: "波音 · 马来西亚航空 737 机队回顾", url: "https://boeing.mediaroom.com/2012-08-07-Boeing-delivers-Malaysia-Airlines-75th-737")),
        standard("sas-736", "北欧航空", name: "历史配色", aircraft: ["b737-600"],
                 palette: .init(body: 0xE4EDF0, primary: 0x223C92, accent: 0xEA432D, pattern: .tailSweep),
                 source: AtlasSource(title: "波音 · 首架 737-600 交付北欧航空", url: "https://boeing.mediaroom.com/1998-09-18-Boeing-Delivers-First-737-600-To-Launch-Customer-SAS")),
        standard("boeing-max-study", "波音", category: .special, name: "展示机配色", aircraft: ["b737-max7", "b737-max10"],
                 palette: .init(body: 0xEDF7FA, primary: 0x143F80, accent: 0x269CCA, pattern: .wideBelly),
                 source: AtlasSource(title: "波音 · 737 MAX 系列展示机", url: "https://www.boeing.com/commercial/737max")),
        standard("continental-762", "美国大陆航空", name: "历史配色", aircraft: ["b767-200er"],
                 palette: .init(body: 0xF6F7F7, primary: 0x1B4674, accent: 0xB08A4C, pattern: .lowStripe),
                 source: AtlasSource(title: "波音 · 美国大陆航空首架 767-200ER 交付", url: "https://boeing.mediaroom.com/2000-11-10-Continental-Takes-Delivery-Of-First-Boeing-767-200ER-Jetliner")),
        standard("ana-773", "全日空", name: "日本国内线配色", aircraft: ["b777-300"],
                 palette: .init(body: 0xF6F8F8, primary: 0x163B96, accent: 0x21ABDA, pattern: .lowStripe),
                 source: AtlasSource(title: "全日空 · 777-300 国内线机型", url: "https://www.ana.co.jp/ja/jp/guide/prepare/seatmap/domestic/773/"))
    ]

    private static func standard(
        _ id: String,
        _ airline: String,
        category: AircraftLivery.Category = .international,
        name: String = "标准涂装",
        aircraft: Set<String>,
        palette: AircraftLivery.Palette,
        source: AtlasSource
    ) -> AircraftLivery {
        AircraftLivery(id: id, name: "\(airline)\(name)", operatorName: airline, category: category,
                       aircraftIDs: aircraft, palette: palette, source: source)
    }
}
