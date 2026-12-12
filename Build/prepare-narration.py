#!/usr/bin/env python3
"""Build bundled flight guide and fictional carrier announcements using local Sherpa-ONNX."""

import argparse
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

VOICES = {
    "captain": (90, 0.97, {
        "briefing": "各位旅客，欢迎登机。我是本次航班的机长。",
        "taxiOut": "正在滑向起飞跑道。",
        "departing": "已进入跑道，准备起飞。",
        "roll": "滑跑加速。",
        "rotate": "抬轮。",
        "gearUp": "飞机已经离开地面，正在爬升。",
        "cruise": "这里是驾驶舱。我们已经进入巡航，祝大家旅途愉快。",
        "turbulence": "现在有些颠簸，请各位旅客系好安全带。",
        "approach": "各位旅客，飞机开始下降。我们即将抵达目的地。",
        "gearDown": "起落架已放下，准备着陆。",
        "flare": "开始拉平。",
        "touchdown": "机轮已经着地。",
        "taxiIn": "我们正在滑入，请等飞机停稳再起身。",
        "arrived": "各位旅客，飞机已经停稳。谢谢大家一路相伴。",
        "goAround": "复飞，重新进近。",
        "aborted": "中止起飞。请重置这次模拟。",
    }),
    "guide": (3, 1.02, {
        "briefing": "欢迎登机。先看看天气，再选一条起飞跑道吧。",
        "taxiOut": "看，飞机开始滑行了。",
        "departing": "这就是起飞跑道。注意看空速表。",
        "roll": "空速在增加。",
        "rotate": "轻抬机头。",
        "gearUp": "飞起来了！看看高度表上的数字。",
        "cruise": "我们进入巡航了。打开地图，看看离目的地还有多远？",
        "turbulence": "感觉到颠簸了吗？这是周围的气流在变化。",
        "approach": "快到了。留意一下，飞机怎样对准跑道？",
        "gearDown": "起落架放好了。你找到跑道中线了吗？",
        "flare": "轻轻抬头。",
        "touchdown": "机轮着地了。",
        "taxiIn": "飞机开始滑入。看看机头转向了哪一边？",
        "arrived": "到啦！打开飞行复盘，看看我们一路飞得怎么样。",
        "goAround": "我们复飞了。",
        "aborted": "跑道用完了。重置航程，再试一次吧。",
    }),
    "story": (49, 0.94, {
        "briefing": "欢迎登机。选好跑道，就可以出发了。",
        "taxiOut": "机轮开始慢慢转动。",
        "departing": "前方的跑道，一直伸向远处。",
        "roll": "引擎声越来越响。",
        "rotate": "机头上扬。",
        "gearUp": "我们离开地面了。身后的跑道，越来越小。",
        "cruise": "现在是巡航时间。从这里往下看，地面就像一张大地图。",
        "turbulence": "有一阵气流经过，飞机开始轻轻颠簸。",
        "approach": "我们开始下降了。远处的机场，很快就会出现在眼前。",
        "gearDown": "跑道越来越近了。",
        "flare": "就快落地了。",
        "touchdown": "机轮落在跑道上了。",
        "taxiIn": "再滑一小段，我们就到啦。",
        "arrived": "飞机停稳了。一路看过的风景，哪一段最让你难忘？",
        "goAround": "我们又飞高了。",
        "aborted": "起飞中止了。重置航程，再来一次吧。",
    }),
}

CARRIERS = {
    # Kokoro v1.1-zh voices are generic synthetic speakers.
    # https://k2-fsa.github.io/sherpa/onnx/tts/all/Chinese-English/kokoro-multi-lang-v1_1.html
    "air-china": (38, 0.97, {
        "briefing": "您好，欢迎搭乘中国国际航空模拟航班。",
        "departing": "起飞前，请确认安全带已经系好。",
        "approach": "请收起小桌板，将座椅靠背放直。",
        "arrived": "感谢您选择国航，祝您一路顺利。",
    }),
    "china-eastern": (15, 0.99, {
        "briefing": "各位旅客，欢迎体验中国东方航空模拟航班。",
        "departing": "请您坐好，系紧安全带。",
        "approach": "请您收好随身物品，准备降落。",
        "arrived": "感谢您的陪伴。东航期待与您再次相见。",
    }),
    "china-southern": (67, 0.96, {
        "briefing": "大家好，欢迎搭乘中国南方航空模拟航班。",
        "departing": "请扣好安全带，准备起飞。",
        "approach": "请将座椅靠背放直，收起小桌板。",
        "arrived": "感谢您搭乘南航。祝您接下来的旅程愉快。",
    }),
    "xiamen-air": (5, 0.99, {
        "briefing": "您好，欢迎搭乘厦门航空模拟航班。",
        "departing": "飞机即将起飞，请您系好安全带。",
        "approach": "请收起小桌板，再检查一下安全带。",
        "arrived": "感谢您选择厦门航空。我们下次再见。",
    }),
    "japan-airlines": (0, 0.95, {
        "briefing": "Welcome aboard this simulated Japan Airlines flight. Please settle in as we prepare to depart.",
        "departing": "We are nearing the runway. Please remain seated with your seat belt fastened.",
        "approach": "Our aircraft is descending. Please stow your tray table as we prepare to land.",
        "arrived": "We have reached our stand. Thank you for joining this Japan Airlines flight simulation.",
    }),
    "singapore-airlines": (1, 0.96, {
        "briefing": "Hello, and welcome to this Singapore Airlines flight simulation. We will be on our way shortly.",
        "departing": "We are preparing for takeoff. Please keep the aisle clear and fasten your seat belt.",
        "approach": "We will be landing shortly. Please put away your loose items and return to your seat.",
        "arrived": "The aircraft is parked. Thank you for flying with Singapore Airlines in this simulation.",
    }),
    "emirates": (2, 0.98, {
        "briefing": "Welcome aboard this Emirates flight simulation. We are making our final preparations to leave the stand.",
        "departing": "Takeoff is just ahead. Please check that your seat belt is secure.",
        "approach": "We have started our descent. Please return your seat to its upright position.",
        "arrived": "This simulated journey has come to an end. Thank you for travelling with Emirates.",
    }),
    "lufthansa": (1, 0.92, {
        "briefing": "Welcome aboard our simulated Lufthansa flight. Please take your seat as we get ready for departure.",
        "departing": "The aircraft is ready for takeoff. Please stay seated and keep your seat belt fastened.",
        "approach": "We are approaching our destination. Please close your tray table before we land.",
        "arrived": "We have arrived and parked. Thank you for taking part in this Lufthansa flight simulation.",
    }),
}

# The base US English lexicon omits these inflections and proper names.
ENGLISH_CARRIER_PRONUNCIATIONS = """airlines ˈ ɛ ɹ l ˌ I n z
arrived ə ɹ ˈ I v d
emirates ˈ ɛ m ə ɹ ə t s
fastened f ˈ æ s ᵊ n d
lufthansa l ˈ ʊ f t h ˌ ɑ n z ə
"""


def generate(sherpa: Path, model: Path, output: Path, cues_to_render: list[str], carriers: bool) -> None:
    rules = ",".join(str(model / f"{item}-zh.fst") for item in ("phone", "date", "number"))
    lexicons = [model / f"lexicon-{item}.txt" for item in ("zh", "us-en")]
    common = [
        str(sherpa),
        f"--kokoro-model={model / 'model.int8.onnx'}",
        f"--kokoro-voices={model / 'voices.bin'}",
        f"--kokoro-tokens={model / 'tokens.txt'}",
        f"--tts-rule-fsts={rules}",
        "--num-threads=2",
    ]

    def render(task):
        voice, speaker, speed, cue, line = task
        prefix = "carrier" if carriers else "narration"
        key = f"{prefix}-{voice}-{cue}"
        comment = ("原创模拟航司广播，人工智能合成语音；Kokoro-82M-v1.1-zh" if carriers
                   else "预制人工智能合成语音；Kokoro-82M-v1.1-zh")
        with tempfile.TemporaryDirectory(prefix=f"{key}-") as temporary:
            wav = Path(temporary) / f"{key}.wav"
            clip_lexicons = lexicons
            if carriers and speaker < 3:
                pronunciations = Path(temporary) / "carrier-lexicon.txt"
                pronunciations.write_text(ENGLISH_CARRIER_PRONUNCIATIONS, encoding="utf-8")
                clip_lexicons = [*lexicons, pronunciations]
            result = subprocess.run([
                *common,
                "--kokoro-lexicon=" + ",".join(map(str, clip_lexicons)),
                f"--sid={speaker}",
                f"--speed={speed}",
                f"--output-filename={wav}",
                line,
            ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            if result.returncode or "OOV word skipped" in result.stderr:
                raise RuntimeError(f"Failed to synthesize all words in {key}:\n{result.stderr}")
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(wav),
                "-af", ("highpass=f=75,loudnorm=I=-19:LRA=7:TP=-2,"
                        "afade=t=in:st=0:d=0.025,areverse,afade=t=in:st=0:d=0.035,areverse,"
                        "adelay=45:all=1,apad=pad_dur=0.09"),
                "-ar", "24000", "-ac", "1", "-c:a", "aac", "-b:a", "48k",
                "-metadata", f"comment={comment}",
                str(output / f"{key}.m4a"),
            ], check=True)
        print(key, flush=True)

    tasks = [(voice, speaker, speed, cue, line)
             for voice, (speaker, speed, cues) in (CARRIERS if carriers else VOICES).items()
             for cue, line in cues.items() if not cues_to_render or cue in cues_to_render]
    output.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(render, tasks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sherpa", type=Path, help="Path to sherpa-onnx-offline-tts")
    parser.add_argument("model", type=Path, help="Unpacked kokoro-int8-multi-lang-v1_1 directory")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--carriers", action="store_true",
                        help="Render fictional cabin announcements to App/Resources/CarrierCabin.")
    parser.add_argument("--cue", action="append", default=[],
                        choices=tuple(VOICES["captain"][2]), help="Limit rendering to this cue; repeat as needed.")
    args = parser.parse_args()
    if args.carriers and not set(args.cue).issubset(CARRIERS["air-china"][2]):
        parser.error("Carrier announcements cover briefing, departing, approach and arrived.")
    folder = "CarrierCabin" if args.carriers else "Narration"
    output = args.output or (Path(__file__).resolve().parents[1] / "App/Resources" / folder)
    generate(args.sherpa.resolve(), args.model.resolve(), output.resolve(), args.cue, args.carriers)
