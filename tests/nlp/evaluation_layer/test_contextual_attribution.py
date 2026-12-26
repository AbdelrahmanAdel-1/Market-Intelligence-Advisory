"""G2 v1.9: what "the company" refers to, comparisons, implied subjects, two-company events.

`DESIGN` are the situations the rules were written for; `UNSEEN` were written afterwards, with other companies and wording,
and were not used to change a rule."""
import pytest

from test_evidence_and_article_release import (A_NEWS, CID, HERMES, OTHER, P_NEWS, PALM, ROUNDUP, TE, UNCERTAIN_T,
                                          codes, evaluate, event)
from test_evidence_and_article_release import cfg, ctx, matcher  # noqa: F401 (fixtures)

T_NEWS = "أعلنت المصرية للاتصالات توقيع اتفاق لمد كابل بحري جديد"
H_NEWS = "أتمت المجموعة المالية هيرميس القابضة صفقة استحواذ جديدة"
FILLER = "وتشهد السوق إقبالا من المستثمرين خلال الفترة الحالية"

# (id, title, body, evidence, assigned company, expected code | None)
DESIGN = [
    ("two_sentences_back", ROUNDUP, f"{P_NEWS}. {FILLER}. وقررت الشركة زيادة رأس المال", "وقررت الشركة زيادة رأس المال", PALM, None),
    ("too_far_back", ROUNDUP, f"{P_NEWS}. {FILLER}. {FILLER} أيضا. {FILLER} كذلك. وقررت الشركة زيادة رأس المال",
     "وقررت الشركة زيادة رأس المال", PALM, UNCERTAIN_T),
    ("headline_names_it_but_the_nearest_sentence_is_about_another", A_NEWS,
     f"{A_NEWS}. {P_NEWS}. وقررت الشركة زيادة رأس المال", "وقررت الشركة زيادة رأس المال", CID, UNCERTAIN_T),
    ("same_quote_belongs_to_the_other_company", A_NEWS, f"{A_NEWS}. {P_NEWS}. وقررت الشركة زيادة رأس المال",
     "وقررت الشركة زيادة رأس المال", PALM, None),
    ("unlisted_company_in_between", A_NEWS, f"{A_NEWS}. وقعت شركة إميرالد للتطوير عقدا جديدا. وقررت الشركة زيادة رأس المال",
     "وقررت الشركة زيادة رأس المال", CID, UNCERTAIN_T),
    ("implied_subject", ROUNDUP, f"{P_NEWS}. وأضافت أن الأرباح زادت بنسبة 20%", "وأضافت أن الأرباح زادت بنسبة 20%", PALM, None),
    ("implied_subject_after_two_companies", ROUNDUP,
     "وقعت بالم هيلز اتفاقا مع المصرية للاتصالات. وأضافت أن الأرباح زادت بنسبة 20%", "وأضافت أن الأرباح زادت بنسبة 20%",
     PALM, UNCERTAIN_T),
    ("only_a_yardstick", ROUNDUP, "ارتفعت أرباح المصرية للاتصالات متفوقة على بالم هيلز",
     "ارتفعت أرباح المصرية للاتصالات متفوقة على بالم هيلز", PALM, UNCERTAIN_T),
    ("the_one_compared_keeps_its_event", ROUNDUP, "ارتفعت أرباح المصرية للاتصالات متفوقة على بالم هيلز",
     "ارتفعت أرباح المصرية للاتصالات متفوقة على بالم هيلز", TE, None),
    ("own_figures_compared_with_last_year", P_NEWS, "ارتفعت أرباح بالم هيلز إلى 300 مليون جنيه مقابل 200 مليون جنيه",
     "ارتفعت أرباح بالم هيلز إلى 300 مليون جنيه مقابل 200 مليون جنيه", PALM, None),
    ("subject_inside_the_quote", ROUNDUP,
     f"{T_NEWS}. وأعلنت مجموعة فودافون العالمية نقل حصتها إلى فوداكوم وهي الشركة التابعة لها",
     "وأعلنت مجموعة فودافون العالمية نقل حصتها إلى فوداكوم وهي الشركة التابعة لها", TE, UNCERTAIN_T),
    # REAL 12355, 12560, 22497: "for the company", "the parent company", "with a company that ..." name nobody new
    ("for_the_company", P_NEWS, f"{P_NEWS}. واعتمدت الجمعية للشركة توزيع كوبون نقدي. وقررت الشركة زيادة رأس المال",
     "وقررت الشركة زيادة رأس المال", PALM, None),
    ("the_parent_company", P_NEWS, f"{P_NEWS}. وكشفت القوائم المستقلة للشركة الأم ارتفاع الأرباح. وقررت الشركة زيادة رأس المال",
     "وقررت الشركة زيادة رأس المال", PALM, None),
]
UNSEEN = [
    ("assembly_after_filler", ROUNDUP, f"{H_NEWS}. {FILLER}. ووافق مجلس الإدارة على توزيع أرباح نقدية",
     "ووافق مجلس الإدارة على توزيع أرباح نقدية", HERMES, None),
    ("assembly_of_the_next_company", ROUNDUP, f"{H_NEWS}. {T_NEWS}. ووافق مجلس الإدارة على توزيع أرباح نقدية",
     "ووافق مجلس الإدارة على توزيع أرباح نقدية", HERMES, UNCERTAIN_T),
    ("profit_rose_without_subject", ROUNDUP, f"{T_NEWS}. وارتفعت إلى 5 مليارات جنيه خلال العام",
     "وارتفعت إلى 5 مليارات جنيه خلال العام", TE, None),
    ("subjectless_after_another_company", T_NEWS, f"{T_NEWS}. {P_NEWS}. وأوضحت أن المشروع يبدأ العام المقبل",
     "وأوضحت أن المشروع يبدأ العام المقبل", TE, UNCERTAIN_T),
    ("compared_with", ROUNDUP, "سجلت أبو قير للأسمدة أرباحا أعلى من المصرية للاتصالات",
     "سجلت أبو قير للأسمدة أرباحا أعلى من المصرية للاتصالات", TE, UNCERTAIN_T),
    ("excluded_from_the_rise", ROUNDUP, "صعدت أرباح أبو قير للأسمدة باستثناء بالم هيلز",
     "صعدت أرباح أبو قير للأسمدة باستثناء بالم هيلز", PALM, UNCERTAIN_T),
    ("both_sides_of_a_deal", ROUNDUP, "وقعت بالم هيلز اتفاقا مع المصرية للاتصالات لتوصيل الخدمات",
     "وقعت بالم هيلز اتفاقا مع المصرية للاتصالات لتوصيل الخدمات", TE, None),
    ("bank_in_between", P_NEWS, f"{P_NEWS}. وأعلن بنك الاستثمار العربي نتائجه. وأضاف مجلس الإدارة أن التوزيعات تأجلت",
     "وأضاف مجلس الإدارة أن التوزيعات تأجلت", PALM, UNCERTAIN_T),
    ("market_sentence_has_no_implied_subject", ROUNDUP, f"{T_NEWS}. وارتفع المؤشر الرئيسي للبورصة بنسبة 1%",
     "وارتفع المؤشر الرئيسي للبورصة بنسبة 1%", TE, UNCERTAIN_T),
    ("other_company_named_plainly", ROUNDUP, f"{H_NEWS}. {T_NEWS}", T_NEWS, HERMES, OTHER),
]


@pytest.mark.parametrize("title,body,evidence,cid,code", [c[1:] for c in DESIGN + UNSEEN],
                         ids=[c[0] for c in DESIGN] + ["unseen_" + c[0] for c in UNSEEN])
def test_expected_decision(cfg, ctx, title, body, evidence, cid, code):  # noqa: F811
    [rep], _, _ = evaluate(cfg, ctx, title, body, [event(evidence, cid)])
    assert codes(rep) == ({code} if code else set()), rep.results[1].details.get("evidence_attribution")


# Market lists: the first four are the situations the rule was written for, the others were written afterwards.
@pytest.mark.parametrize("body, company, expected", [
    ("تصدر الأسهم الأكثر ارتفاعا سهم المصرية للاتصالات بنسبة 9% ليغلق عند 20 جنيها", TE, UNCERTAIN_T),
    ("البورصة تصعد 1.3% بدعم ارتفاع سهم المصرية للاتصالات", TE, UNCERTAIN_T),
    ("جني أرباح سهم المصرية للاتصالات يعيق EGX30 عن الصعود", TE, UNCERTAIN_T),
    ("أعلنت المصرية للاتصالات ارتفاع أرباحها، وصعد السهم ليغلق عند 20 جنيها", TE, None),
    ("وجاء سهم بالم هيلز للتعمير ضمن الأكثر تراجعا خلال جلسة اليوم", PALM, UNCERTAIN_T),
    ("وقعت بالم هيلز للتعمير عقد تمويل، ليصبح سهمها ضمن الأكثر نشاطا", PALM, None),
    ("إدارة البورصة تعلن انضمام بالم هيلز للتعمير إلى EGX30", PALM, None),
    ("سهم بالم هيلز للتعمير يرتفع 5% خلال أسبوع", PALM, None),          # one company alone: not a list
])
def test_market_lists(body, company, expected, cfg, ctx, matcher):  # noqa: F811
    [rep], _, _ = evaluate(cfg, ctx, body, body, [event(body, company)])
    assert codes(rep) == ({expected} if expected else set()), rep.results[1].details.get("evidence_attribution")
