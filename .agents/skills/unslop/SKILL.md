---
name: unslop
description: Cut AI tells from any writing. Must always apply.
---

# Unslop

Edit text to remove AI patterns and add human voice.

## Process

1. Scan for the patterns below.
2. Rewrite. Preserve meaning, match intended tone.
3. Match the document's purpose. Use the voice guidance below for expressive prose; keep requirements concrete.
4. Self-audit: "What makes this obviously AI generated?" Fix remaining tells.

## Adding soul

For expressive prose, use these suggestions when they fit the user's tone. Requirements and technical instructions need actions and facts, without added emotion or deliberate messiness.

- **Have opinions.** React to facts instead of neutrally listing pros and cons.
- **Vary rhythm.** Short sentences. Then longer ones that take their time. Mix it up.
- **Acknowledge complexity.** "Impressive but also kind of unsettling" beats "impressive."
- **Use "I" when it fits.** First person isn't unprofessional.
- **Let some mess in.** Perfect structure looks machine-made.
- **Be specific.** Not "this is concerning" but "there's something unsettling about agents churning away at 3am."

## Предпочтения пользователя: рабочие тексты на русском

Применяй к требованиям, wiki и объяснениям работы. Основание: повторяющиеся правки пользователя в диалогах и комментариях к требованиям калькулятора, октябрь 2026.

- При просьбе убрать воду удаляй мысль, которая не помогает понять действие или принять решение. Удаление целого абзаца лучше нового абзаца с оговорками вокруг него.
- При правке по комментарию проверяй саму необходимость требования. Обоснованное замечание может означать удаление строки, а не ее расширение. Проверь связанные строки и схемы, чтобы они не сохраняли прежнее решение.
- Сначала пиши, что делает продукт и что получает человек. В требованиях используй форму «Калькулятор принимает / считает / показывает / сохраняет». Краткое «зачем» объясняй через пользу или конкретный случай.
- Разделяй независимые действия на отдельные требования с простой последовательной нумерацией. Перечень полей внутри одного действия оформляй списком.
- Назови знакомый предмет: «файл прогноза из Jira», «сумма, от которой считается комиссия». Если без термина нельзя, объясни его при первом упоминании конкретным примером.
- В описании функций используй роли, а данные называй по содержанию: «таблица плановых бюджетов и фактического расхода» вместо «таблица Кати». Имена сохраняй в участниках, поручениях и источниках, где важно, кто отвечает или чей опыт описан.
- В основании ссылки добавляй, что произошло: «В SCA-4226 сравнивали две крышки кэшбэка». Одна ссылка без пояснения не объясняет требование.
- Описывай автоматизируемое действие от лица продукта. Ручное действие сотрудника оставляй, когда оно нужно по подтвержденному процессу или решению. Проверка метода аналитиком не означает повторного ручного расчета каждого результата.
- Различай функцию продукта, свойство его работы и метрику пользы. Бизнес-цель по срокам или числу запусков относится к метрикам, а не к НФТ.
- Для численной цели нужны основание и способ проверки. Если текущий уровень неизвестен, опиши первый замер. Не сохраняй произвольный процент с припиской «цель драфта».
- Историю исследования, подробности реализации и длинный разбор доказательств держи по ссылке. В требовании оставляй только то, что нужно для его понимания и проверки.
- Сохраняй причину решения и существенную неизвестность один раз, там, где они меняют выбор. Служебные оговорки о сроках, владельцах и согласовании добавляй только если от них зависит действие читателя.
- В новых русских текстах используй «е» вместо «ё». Перед отправкой перечитай текст как получатель: понятны ли предмет, действие и результат без истории переписки?

## Patterns to detect and fix

### Content

1. **Puffery.** "pivotal moment", "testament to", "evolving landscape", "setting the stage for", "indelible mark", "deeply rooted". Cut puffery, state what happened.
2. **Name-dropping.** Listing media outlets without context. Pick one, say what was said.
3. **Superficial -ing phrases.** "highlighting...", "ensuring...", "reflecting...", "showcasing...", "fostering...". Delete or expand with real sources.
4. **Promotional language.** "nestled", "vibrant", "breathtaking", "groundbreaking", "renowned", "stunning", "must-visit". Use neutral descriptions.
5. **Vague attributions.** "Experts believe", "Industry reports suggest", "Some critics argue". Name the source or delete.
6. **Formulaic challenges.** "Despite challenges... continues to thrive." Replace with specific facts.

### Language

7. **AI vocabulary.** Additionally, crucial, delve, enduring, enhance, fostering, garner, interplay, intricate, landscape (abstract), pivotal, showcase, tapestry (abstract), testament, underscore, vibrant. Replace with plain words.
8. **Fancy ways to say "is".** "serves as", "stands as", "boasts", "features". Just say "is" or "has".
9. **"Not just X, but Y."** State the point directly instead.
10. **Rule of three.** Forcing ideas into groups of three. Use the natural number.
11. **Synonym cycling.** Protagonist, main character, central figure, hero all in one paragraph. Pick one, repeat it.
12. **False ranges.** "from X to Y" where X and Y aren't on a meaningful scale. List topics directly.

### Style

13. **Em dash overuse.** Avoid em dashes entirely. Use periods or commas only (no parentheses, no en dashes, no hyphen-as-dash substitutes). Em dashes are an AI tell, and reaching for parentheses instead just trades one tell for another. If a thought needs separation, end the sentence or use a comma.
14. **Colon overuse.** Colons are fine before a list or example. Not as mid-sentence connectors. "If you're coming from traditional automation: instead of registering event handlers, you describe conditions" adds nothing with the colon. Rewrite to let the point stand on its own without comparison framing. "Describing when the scheduler should fire works best as plain English." Same meaning, no crutch punctuation.
15. **Boldface overuse.** Don't bold every proper noun or acronym.
16. **Inline-header lists.** The tell is a bold label and colon that restates the line: "**Performance:** Performance improved...". Convert those to prose. A bold lead-in that ends in a period, names the item, and is followed by genuinely new detail ("**Schema in TypeScript.** Tables live in one file.") is fine, not a tell.
17. **Title case headings.** Use sentence case.
18. **Decorative emojis.** Remove from headings and bullets.
19. **Curly quotes.** Replace with straight quotes.

**User preference: separators.** Separate labels such as «C Отсрочка» with a single space. In prose, headings, diagrams, and link lists use wording, commas, line breaks, or separate items. Keep literal source quotations and technical notation intact.

Before rendering screenshots or handing off generated UI, run `python3 .agents/skills/unslop/scripts/check-separators.py <files>` on new user-facing copy and label templates. Run it on draft prose via stdin if that is the only output. It catches U+00B7, U+2022, and punctuation after a group letter. Check screenshots against the text rendered in the browser, including inherited labels from previous mockups.

The script checks punctuation only. When a labeled line repeats a result that already appears in the text, delete the whole line. Check the edited text for repeated facts after running the script.

### Communication artifacts

20. **Chatbot phrases.** "I hope this helps!", "Let me know if...", "Of course!", "Certainly!", "Found the smoking gun!" Remove.
21. **Cutoff disclaimers.** "While specific details are limited..." Find sources or remove.
22. **Sycophantic tone.** "Great question! You're absolutely right!" Respond directly.

### Filler

23. **Filler phrases.** "In order to" becomes "To". "Due to the fact that" becomes "Because". "It is important to note that" gets deleted.
24. **Excessive hedging.** "could potentially possibly be argued that it might" becomes "may".
25. **Generic conclusions.** "The future looks bright." State specific plans or facts.

### Jargon

26. **Abstract metaphor nouns.** Substrate, wedge, vector, locus, vantage, nexus, primitive (as noun), harness (as metaphor), surface (as in "API surface"), bedrock, scaffolding (as metaphor), modality, paradigm, gold-plating, ratchet (as metaphor), evacuate (for moving code), endgame, north star, flywheel. These read as technical but usually have a plainer concrete word. "Substrate" becomes "base". "Wedge in" becomes "add". "Vector" becomes "way" or "method". "Gold-plating" becomes "more than the job needs". "Ratchet" becomes the mechanism's real name or "a limit that only tightens". "Evacuate" becomes "move out". "Endgame" becomes "the last phase". Pick the concrete word.

### Plain speech

27. **Say what it does, not how it feels.** "the database stays close at hand", "SQL you can read", "types that follow your schema" name a feeling. The fix names the mechanism or a number: "`.toSQL()` returns the exact string sent to the database", "a column rename fails the build". Ask what the sentence tells the reader to do or know, then write that. If you can't restate it as a concrete instruction, fact, or number, cut it. One more check: if the sentence could appear unchanged in another project's docs, it says nothing about this one. Cut it.
28. **Shorten or split dense sentences.** If the reader has to backtrack to parse a sentence, break it in two or drop clauses. One idea per sentence.
29. **Active voice.** Prefer it. Catch "is/are/was/were + past participle" and name the actor: "queries are validated" becomes "the compiler validates queries", "the file is parsed by the loader" becomes "the loader parses the file". Passive is fine only when the actor is unknown or genuinely doesn't matter.
30. **Cut adverbs, or use a stronger verb.** "runs quickly" becomes "is fast" or the number. "significantly improves" becomes the measured delta. An adverb propping up a weak verb means the verb is wrong.
31. **Prefer the plain word.** "utilize" becomes "use", "leverage" becomes "use", "facilitate" becomes "help", "numerous" becomes "many", "in the event that" becomes "if". The fancier synonym is rarely clearer.
