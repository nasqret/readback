import json, sys
from pathlib import Path
t = json.load(open(Path(__file__).resolve().parent / "letter-table.json", encoding="utf-8"))
ck = t["checks"]
c1 = ck["one_meaning_per_letter_per_scope"]; c2 = ck["no_glyph_in_two_alphabets"]; c3 = ck["light_forms_full_forms_arity"]; c4 = ck["no_light_form_where_its_letter_has_another_meaning"]
print("CHECK 1 one meaning per letter per scope: %s" % ("PASS" if c1["unresolved"] == 0 and c1["two_old_letters_given_the_same_new_glyph_in_one_note"] == 0 else "FAIL"))
print("   %d second meanings in one note + %d global-letter reuses examined; unresolved %d; resting on the default declaration (D15) %d; two meanings given one new glyph %d"
      % (c1["in_note_items"], c1["global_reuse_pairs"], c1["unresolved"], c1["resting_on_the_default_declaration"], c1["two_old_letters_given_the_same_new_glyph_in_one_note"]))
print("CHECK 2 no glyph in two alphabets: %s" % ("PASS" if not c2["glyph_classes_in_two_alphabets"] and not c2["glyph_classes_also_handout_wide"] else "FAIL"))
print("   alphabet sizes %s; shared glyph classes %d; glyph classes that are also handout-wide %d" % (c2["sizes"], len(c2["glyph_classes_in_two_alphabets"]), len(c2["glyph_classes_also_handout_wide"])))
print("CHECK 3 light forms have a full form with the exact number of Lean arguments: %s" % ("PASS" if c3["wrong"] == 0 else "FAIL"))
print("   %d light forms with a Lean signature: %d exact, %d wrong; %d without Lean declaration (macros, fields)" % (c3["checked_with_lean_signature"], c3["ok"], c3["wrong"], c3["no_lean_declaration_or_no_signature"]))
bad = c4["new_letter_vs_light_head"]
print("CHECK 4 no light form where its letter has another meaning: %s" % ("PASS" if bad == 0 else "FAIL"))
print("   %d light forms with a single-letter head; resolution %s; withheld by default %d pairs (%d arguments); new letters equal to a light head %d"
      % (c4["light_forms_with_a_single_letter_head"], c4["resolution"], len(c4["withheld_by_default"]), c4["arguments_withheld_by_default"], bad))
print("DEFAULTS for the owner:", len(t["defaults"]))
tot = t["counts"]["total"]; print("COUNTS: written %d, firm %d, conditional %d, optional %d, upper bound %d, withdrawn %d, head renames %d" % (tot["written"], tot["firm"], tot["conditional"], tot["optional"], tot["upper_bound"], tot["withdrawn"], tot["withheld"]))
print("SIZE: %d handout-wide letters, %d handout-wide conventions, %d chapter conventions, %d renames, %d letters in letters[], %d light forms" % (
    len(t["handout_wide"]["letters"]), len(t["handout_wide"]["conventions"]), len(t["conventions"]), len(t["renames"]), len(t["letters"]), sum(len(c["light_forms"]) for c in t["conventions"])))
