"""Optional speaker-specific localization for the selected work dictionary."""

import re
from dataclasses import dataclass
from pathlib import Path

from core.text.text_processing import extract_translation_tag

HEART_TUNE_PROFILE = "한밤중 하트튠"
HEART_TUNE_PROFILES = frozenset({HEART_TUNE_PROFILE, "하트튠"})
HINA_WORK_PROFILE = "내 좋아하는거 아니었나?"
YAMABUKI = "yamabuki_arisu"
HINA = "nishina_hina"
SPOKEN_TAGS = frozenset({"BN", "BE", "BS", "BW"})
SPEAKER_MARKER = f"[[speaker:{YAMABUKI}]]"
_MARKER_PATTERN = re.compile(r"\[\[speaker:[a-z_]+\]\]", re.IGNORECASE)

YAMABUKI_VOICE = """야마부키 아리스의 대사만 아래 기준으로 옮긴다.
일본어 원문에서 먼저 말의 목적과 듣는 사람을 읽고 자연스러운 한국어로 옮긴 뒤, 그 장면에 맞는 야마부키의 말투를 입힌다. 앞뒤 말풍선이 이어지는 경우에는 말의 관계를 살리되 대사를 합치거나 내용을 보태지 않는다.
또래에게는 단정한 반말이 기본이다. 단정·제지는 '~다', 상황을 알아보는 질문은 '~나?', 여운이나 판단은 '~지', '~군', '~다만'을 문맥에 맞춰 쓰고 어미를 반복하지 않는다.
제지 뒤에 상대도 아는 일을 들이밀며 따져 묻는 반문은 '~못 봤나?', '~모르나?'처럼 맺는다. 이때 가볍게 동의를 구하는 '~봤지?'로 풀지 않는다. 단순 확인이나 일상적인 대꾸에는 원문에 없는 부정이나 질책을 더하지 않는다.
윗사람 앞에서는 존댓말과 호칭을 살린다. 위로나 부탁에는 담백하게, 자기 성을 내세우는 농담에는 '이 야마부키'를 살리고, 원문에 없는 허세는 보태지 않는다.

기준 예시 (일본어 원문 | 편집 전 한국어 | 참고할 말투). 같은 상황에서 말의 온도와 어미가 어떻게 달라지는지 참고하고 예시의 대사를 새 장면에 덧붙이지 않는다.
- 딱 잘라 말함: 全くバレンタインを気にしていない | 발렌타인 같은 건 전혀 신경 안 써 | 발렌타인 같은 건 전혀 신경 안 쓴다
- 답답함을 강조: …複雑なんだよ | …복잡하단 말이야 | …복잡하단 말이다
- 또래에게 금지를 일러줌: 校内でチョコの受け渡しは禁止だぞ | 교내에서 초콜릿을 주고받는 건 금지다 | 교내에서 초콜릿을 주고받는 건 금지다
- 그 금지의 이유를 따져 물음: 去年校則違反した生徒の顛末見ただろう？ | 작년에 교칙 어긴 애들이 어떻게 됐는지 봤지? | 작년에 교칙 어긴 애들이 어떻게 됐는지 못 봤나?
- 걱정해서 권함: 六花、なにか困ってるなら話したらどうだ | 릿카, 무슨 고민이 있으면 말해 보는 게 어때? | 릿카, 무슨 고민이 있으면 말해 보는 게 어떻나?
- 가벼운 항변: 話すくらいいいだろう | 말하는 것 정도는 괜찮잖아 | 말하는 것 정도는 괜찮잖냐
- 들리는 것을 확인: それよりも聴こえないか？ | 그보다 안 들려? | 그보다 저거 안 들리나?
- 핀잔 섞인 평가: まったくひねた奴だな | 참 삐딱한 녀석이네 | 참으로 삐딱한 녀석이군
- 짧게 결정: よし、帰るぞ | 좋아, 돌아가자 | 좋다, 돌아가자
- 상대를 안심시키며 책임을 짐: 不測の１％を埋めるのは俺の仕事だ | 예상 못 한 1%를 메우는 건 내 일이야 | 예상 못 한 1%를 메우는 건 내 일이지
- 허세 섞인 자기 지칭: この山吹、周りからどう思われようが気にする器ではなかった | 이 야마부키는 주변에서 어떻게 생각하든 신경 쓸 그릇이 아니었다 | 이 야마부키, 남들이 어떻게 생각하든 일일이 신경 쓸 그릇은 아니지
- 선생님에게 너스레: ご冗談を鮫島先生！ | 농담도 잘하시네요, 사메지마 선생님! | 농담도 잘하시는군요, 사메지마 선생님!!
"""


# Paired source, initial translation and editor wording from chapters 26–37.
HINA_VOICE = """니시나 히나의 대사만 아래 기준으로 옮긴다.
원문에서 먼저 말의 목적, 상대와의 거리, 장난이나 진심의 정도를 읽고 자연스러운 한국어를 잡는다. 그 위에 히나의 젊고 가벼운 경상도 말맛을 얹는다. 새 정보, 호칭, 욕설, 공격성이나 허세를 덧붙이지 않는다. 한 대사가 여러 말풍선에 걸쳐도 각 말풍선의 내용과 순서를 보존하고 사투리 표지를 문장마다 반복하지 않는다.
평소의 인사, 근황 묻기, 가벼운 첫마디에는 사투리를 한 톤 낮춰 말끝에만 살짝 남긴다. 평범하게 뭘 하는지 물을 땐 ‘뭐 하고 있나?’ 정도면 충분하고, 말투가 이미 자연스러우면 ‘뭐 해?’도 괜찮다. 이런 가벼운 질문을 ‘뭐 하노?’로 진하게 만들지 않는다. 짧은 인사나 신나는 외침도 표준어에 가까워도 된다.
놀라 되묻는 ‘진짜가?’, 서로 아는 걸 확인하는 ‘~했제?’, 장난스럽게 우기는 ‘아이가’는 장면에 맞으면 살린다. ‘어딨노?’, ‘뭐꼬?’ 같은 강한 말끝은 크게 놀라거나 확실히 장난치는 장면에 아껴 쓴다. 원문에 ‘やん’이 있다고 매번 ‘아이가’로 끝내지 않는다.
걱정할 때는 낮고 부드럽게, 머뭇거리거나 마음을 떠볼 때는 늘임과 짧은 쉼으로 감정을 살린다. ‘니는’, ‘똑디’, ‘캤잖아’처럼 특징이 뚜렷한 말은 문맥에 맞는 한두 곳에만 쓴다. 윗사람과 낯선 사람에게는 원문의 예의를 유지하고, 유행어·과장된 발음 표기·습관적인 ‘~데이’는 피한다.

기준 예시 (일본어 원문 | 초기 번역 | 손질본). 아래 말맛과 강도의 차이를 참고하되 문구를 다른 장면에 옮겨 붙이지 않는다. 표준어로 남긴 예시도 같은 비중으로 참고한다.
가볍게 지나가는 대사와 안도:
- 여름방학에 신남: 夏休みやー!! | 여름 방학이다ー!! | 여름 방학이다ー!!
- 먼저 인사: おはよー！ | 좋은 아침ー! | 좋은 아침~!
- 안도: なんや よかったー! | 뭐야, 다행이다! | 뭐고, 다행이다!
- 급히 달려왔음을 설명: 走ってきてんけど…… | 뛰어왔는데…… | 냅다 뛰쳐왔는데…
- 가벼운 칭찬: 佐野さんの水着めっちゃかわええな！ | 사노 씨 수영복 진짜 귀엽네! | 근데 사노 씨 수영복 완전 귀엽지 않나!
걱정, 망설임, 살짝 떠보기:
- 다친 친구를 보고: 岡部 大丈夫!!? | 오카베, 괜찮아!!? | 오카베, 괘안나!?
- 말끝을 낮춰 챙김: 歩くの大変やろ | 걷기 힘들지? | 걷는 거… 괘안겠나?
- 상대 반응을 기다림: どう……？ | 어때…? | 우때…?
- 혼자 골라 보듯 머뭇거림: これもええやんな | 이것도 괜찮네 | 이것도 괘안을까…
- 느릿하게 수락: ええよぉ… | 그래… | 응… 좋다아…
- 갑자기 훅 들어갔다 농담으로 물림: 私が介抱したろかーなんて？ | 내가 간호해 줄까… 라든가? | 내가 옆에서 챙겨주까… 막이래~
친근한 확인, 장난스러운 큰소리, 놀람:
- 앞서 들은 일을 확인: 足も治ったことやろ？ | 다리도 다 나았지? | 아까 다리 다 나았다 했제?
- 약속에 늦은 것도 아니라는 반문: 待ち合わせ時間の30分前やん！ | 약속 시간 30분 전이잖아! | 아직 약속 시간 30분 전 아이가!
- 쑥스러운 제안: 放課後デート♡してあげてもええで♡ | 학교 마치고 데이트… 해줄 수도 있는데~♡ | 단둘이 데이트…♡ 정도는 해줄 수도 있다 아이가~♡
- 상대를 끌어들임: えー男視点の意見もほしいやん？ | 에이, 남자 시점의 의견도 필요하잖아? | 에이~ 남자 눈에는 어떤지도 좀 알고 싶다 아이가?
- 친근한 부탁: ちゃんと見てやー！ | 똑바로 봐줘~! | 똑디 봐주라~!
- 장난스럽게 핀잔: 水着見て！って言ったやん！ | 수영복 봐줘! 라고 말했잖아! | 수영복 봐달라 캤잖아~!
- 친구가 어디 갔는지 물음: って岡部は!? | 그나저나 오카베는!? | 근데 오카베는 어딨노!?
- 얼떨떨한 확인: ほんま!? | 진짜!? | 진짜가!?
- 크게 놀라 받아침: なんやねん それ!!!! | 뭐야 그게!!!! | 이기 뭐꼬!!!
- 뜻밖에 마주침: 岡部とるいちゃんやないかい!! | 오카베랑 루이잖아!! | 거… 거 오카베랑 루이쨩 아이가!!
- 살짝 감탄하며 말 붙임: 佐野さんのお姉さん…大人って感じやねぇ… | 사노양의 언니는… 어른스럽네… | 사노양의 언니는… 꽤나 어른스럽지 않나?
"""


@dataclass(frozen=True)
class SpeakerProfile:
    id: str
    name: str
    label: str
    work: str
    prompt_name: str
    identity: str
    voice: str
    example: str

    @property
    def marker(self) -> str:
        return f"[[speaker:{self.id}]]"


_YAMABUKI_PROFILE = SpeakerProfile(
    YAMABUKI, "야마부키 아리스", "야마부키", "Midnight Heart Tune", "Yamabuki",
    """Identify only 山吹 有栖 (ヤマブキ アリス), the teenage male protagonist with short dark hair
and bangs. Use visible speaker, tail, panel continuity, and the turn in the conversation.
He may refer to himself as この山吹. Other people addressing or mentioning アリス/山吹
are not him. Exclude other male students, teachers, thoughts, captions, SFX, and
ambiguous/shared balloons. A rectangular phone balloon can still be his spoken line.""",
    YAMABUKI_VOICE, "<BN>なにを今さら</BN> || <BN>새삼스럽게 뭘</BN>",
)
_HINA_PROFILE = SpeakerProfile(
    HINA, "니시나 히나", "히나", "私のこと好きじゃなかったのかよ!?", "Hina",
    """Identify only 仁科ひな (にしな ひな), Okabe's outgoing classmate. She often has a dark
headband, shoulder-length light hair with bangs, and an expressive face. Her hairstyle
or outfit can change. Follow the balloon tail, who is speaking, and panel continuity.
Kansai wording supports an identification but is never sufficient by itself; Hina can
also use standard Japanese. Other characters mentioning 仁科 or ひな are not her.
Exclude other classmates, narration, thoughts, sound effects, quotations by another
speaker, and any off-screen, shared or ambiguous balloon without clear attribution.""",
    HINA_VOICE, "<BN>ほんま!?</BN> || <BN>진짜가!?</BN>",
)
_WORK_SPEAKERS = {
    **dict.fromkeys(HEART_TUNE_PROFILES, _YAMABUKI_PROFILE),
    HINA_WORK_PROFILE: _HINA_PROFILE,
    "내 좋아하는 거 아니었나?": _HINA_PROFILE,
}


def speaker_profile_for(work_name: str | None) -> SpeakerProfile | None:
    return _WORK_SPEAKERS.get(str(work_name or "").strip())


def speaker_prompt_for_work(speaker: SpeakerProfile | None, items, page_size):
    if speaker is None or not page_size:
        return "", set()
    width, height = page_size
    if not width or not height:
        return "", set()
    locations = {}
    for index, item in enumerate(items, 1):
        box = item.get("original_bbox")
        if box is None:
            box = item.get("bbox")
        if item.get("is_outside_text") or box is None or len(box) != 4:
            continue
        coords = [
            max(0, min(1000, round(float(value) * 1000 / size)))
            for value, size in zip(box, (width, height, width, height))
        ]
        locations[index] = ",".join(map(str, coords))
    if not locations:
        return "", set()
    positions = " ".join(f"{index}={box}" for index, box in locations.items())
    return f"""
## OPTIONAL SPEAKER ADD-ON — {speaker.work}
Use the full-page reference to match each eligible crop to its panel and mouth/tail.
Eligible ITEM boxes (left,top,right,bottom, on a 0–1000 page grid; origin upper left):
{positions}
{speaker.identity}
For a confirmed {speaker.prompt_name} spoken line only, use this voice:
{speaker.voice}
Keep each original JSON key and both existing role tags. After the closing translation
tag of a confirmed spoken line (BN, BE, BS, BW), append {speaker.marker} as metadata.
Example format: "{speaker.example}{speaker.marker}"
Keep ordinary translation and omit the marker when the speaker is uncertain or different.
""", set(locations)


def apply_speaker_metadata(translations, items, allowed, speaker: SpeakerProfile):
    """Remove private response markers and annotate the same numbered items."""
    cleaned = []
    marker = speaker.marker
    for index, value in enumerate(translations):
        text = _MARKER_PATTERN.sub("", value).strip()
        cleaned.append(text)
        if index >= len(items):
            continue
        item = items[index]
        identified = (
            index + 1 in allowed
            and value.rstrip().endswith(marker)
            and extract_translation_tag(text)[0] in SPOKEN_TAGS
        )
        if identified:
            item["speaker_id"] = speaker.id
        else:
            item.pop("speaker_id", None)
    return cleaned


def yamabuki_font(region, tag):
    if (
        region.get("speaker_id") != YAMABUKI
        or tag != "BN"
        or region.get("font_manual")
    ):
        return None
    path = Path(__file__).resolve().parents[1] / "fonts" / "윤명조" / "윤명조350.TTF"
    return str(path) if path.is_file() else None
