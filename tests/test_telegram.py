
from clipcast.config import Config
from clipcast.models import Clip, Highlight
from clipcast.telegram_bot import Bot

OWNER = 42


class FakeAPI:
    def __init__(self):
        self.calls = []
        self.videos = []

    def call(self, method, **p):
        self.calls.append((method, p))
        return []

    def send_video(self, chat_id, path, caption="", reply_markup=None):
        self.videos.append((path, caption, reply_markup))

    def texts(self):
        return [p["text"] for m, p in self.calls if m == "sendMessage"]


def make(tmp_path):
    cfg = Config(workdir=tmp_path)
    api = FakeAPI()
    return Bot(cfg, api, OWNER), api


def msg(text, chat=OWNER):
    return {"update_id": 1, "message": {"chat": {"id": chat}, "text": text}}


def press(data, chat=OWNER):
    return {"update_id": 2, "callback_query": {"id": "x", "from": {"id": chat}, "data": data,
                                               "message": {"message_id": 7, "chat": {"id": chat}}}}


def test_strangers_are_ignored_and_get_their_id(tmp_path):
    bot, api = make(tmp_path)
    bot.handle_update(msg("https://youtu.be/abc", chat=99))
    assert bot.draft is None and "99" in api.texts()[0]


def test_stranger_buttons_ignored(tmp_path):
    bot, api = make(tmp_path)
    bot.draft = bot.new_draft("https://youtu.be/abc")
    bot.handle_update(press("go", chat=99))
    assert bot.jobs.empty()


def test_link_opens_card_and_buttons_change_it(tmp_path):
    bot, api = make(tmp_path)
    bot.handle_update(msg("clip this https://youtu.be/abc please"))
    assert bot.draft.url == "https://youtu.be/abc"
    bot.handle_update(press("set:count:5"))
    bot.handle_update(press("set:angle:funny"))
    bot.handle_update(press("set:layout:zoom"))
    bot.handle_update(press("set:gap:30m"))
    bot.handle_update(press("tog:review"))
    d = bot.draft
    assert (d.count, d.angle, d.layout, d.gap, d.review) == (5, "funny", "zoom", "30m", False)
    bot.handle_update(press("tog:youtube"))
    assert "youtube" not in bot.draft.platforms


def test_go_queues_job_and_job_cfg_applies_choices(tmp_path):
    bot, api = make(tmp_path)
    bot.handle_update(msg("https://youtu.be/abc"))
    bot.handle_update(press("set:gap:2h"))
    bot.handle_update(press("go"))
    d = bot.jobs.get_nowait()
    jc = bot.job_cfg(d)
    assert jc.post.interval_minutes == 120 and jc.clip.count == 3
    assert bot.cfg.post.interval_minutes != 120  # the shared config is untouched


def test_review_approve_queues_clip(tmp_path):
    bot, api = make(tmp_path)
    f = tmp_path / "c.mp4"
    f.write_bytes(b"x")
    clip = Clip(f, Highlight(0, 10, 1.0, "hi", title="T"), "src", "u", {"youtube": "cap"})
    jc = bot.job_cfg(bot.new_draft("u"))
    jc.post.platforms = ["youtube"]
    bot.send_for_review(clip, jc)
    key = next(iter(bot.reviews))
    assert api.videos and api.videos[0][0] == f
    bot.handle_update(press(f"rv:ok:{key}"))
    assert bot.status_text() != "Queue is empty."
    assert not bot.reviews


def test_review_skip_drops_clip(tmp_path):
    bot, api = make(tmp_path)
    f = tmp_path / "c.mp4"
    f.write_bytes(b"x")
    clip = Clip(f, Highlight(0, 10, 1.0, "hi"), "src", "u", {})
    bot.send_for_review(clip, bot.job_cfg(bot.new_draft("u")))
    key = next(iter(bot.reviews))
    bot.handle_update(press(f"rv:no:{key}"))
    assert bot.status_text() == "Queue is empty."


def test_help_and_status(tmp_path):
    bot, api = make(tmp_path)
    bot.handle_update(msg("/help"))
    bot.handle_update(msg("/status"))
    bot.handle_update(msg("hello"))
    assert "Queue is empty." in api.texts()


def test_first_start_claims_ownership(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bot, api = make(tmp_path)
    bot.owner_id = None
    bot.handle_update(msg("/start", chat=5))
    assert bot.owner_id == 5 and "TELEGRAM_CHAT_ID=5" in (tmp_path / ".env").read_text()
    bot.handle_update(msg("https://youtu.be/a", chat=99))
    assert bot.draft is None


def test_set_buttons_cannot_change_other_fields(tmp_path):
    bot, api = make(tmp_path)
    bot.handle_update(msg("https://youtu.be/abc"))
    bot.handle_update(press("set:url:https://evil.example/x"))
    bot.handle_update(press("set:platforms:all"))
    bot.handle_update(press("set:count:lots"))
    d = bot.draft
    assert d.url == "https://youtu.be/abc"
    assert isinstance(d.platforms, list) and isinstance(d.count, int)
