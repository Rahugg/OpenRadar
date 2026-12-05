"""Explicit fiction for presentation checks, isolated from collected observations."""
import json

from radar.articles import render_markdown
from radar.preferences import label


def example(period='primary',language='ru'):
    weekly=period=='weekly'
    sections=[
        {'title':label(language,'Небольшие Agent Skills вместо одной длинной инструкции','Small Agent Skills instead of one long instruction'),
         'paragraphs':[label(language,'В вымышленном эксперименте команда разделила правила работы агента на три навыка: чтение задачи, изменение кода и проверку результата. Агент загружает нужный навык перед соответствующим этапом, а не получает все инструкции сразу.',
                            'In this fictional experiment, a team separated agent instructions into three skills: reading a task, changing code, and checking the result. The agent loads the relevant skill before each stage.'),
                       label(language,'Это проверяемая идея, а не доказанное улучшение. Для сравнения нужны одинаковые задачи, один набор тестов и учёт расхода контекста. Само уменьшение инструкции ещё не подтверждает рост качества.',
                            'This is a testable idea, not a demonstrated improvement. A comparison needs identical tasks, the same tests, and context usage measurements. Shorter instructions alone do not establish better quality.')],
         'sources':[{'url':'https://example.org/fiction/agent-skills','label':label(language,'Вымышленная публикация: эксперимент с навыками','Fictional publication: skills experiment'),'date':None}]},
        {'title':label(language,'Минимальный coding agent с явной проверкой результата','A minimal coding agent with explicit result checks'),
         'paragraphs':[label(language,'Другой вымышленный проект оставляет агенту небольшой набор инструментов и запускает тесты после каждой правки. Решение о следующем шаге принимается по результатам проверки; неудачный тест возвращается агенту как обратная связь.',
                            'A second fictional project gives an agent a small tool set and runs tests after each edit. Test results determine the next step, and failures become feedback for the agent.'),
                       label(language,'Такой подход полезно сравнивать с существующим рабочим процессом на реальной задаче. В демонстрации нет измерений скорости, стоимости или надёжности — делать выводы о преимуществе инструмента пока нельзя.',
                            'Compare this approach with an existing workflow on an actual task. This demonstration contains no speed, cost, or reliability measurements, so no advantage is established.')],
         'sources':[{'url':'https://example.org/fiction/minimal-agent','label':label(language,'Вымышленный репозиторий','Fictional repository'),'date':None}]},
    ]
    if weekly:
        sections.insert(0,{'title':label(language,'От инструкций к проверяемому циклу работы','From instructions to a verifiable work cycle'),
           'paragraphs':[label(language,'В этой вымышленной недельной подборке связаны две идеи: выдавать агенту контекст по мере необходимости и проверять результат каждого этапа. Они решают разные задачи: первая ограничивает входной контекст, вторая даёт наблюдаемую обратную связь.',
                              'This fictional weekly review connects two ideas: supplying context when needed and checking each stage. They address different problems: one bounds input context, while the other supplies observable feedback.'),
                         label(language,'Это синтез демонстрационных примеров, а не тенденция реальной недели. Практический следующий шаг — проверить оба изменения по отдельности на одинаковых задачах и сравнить качество патчей.',
                              'This synthesizes demonstration examples, not a real weekly trend. A useful next step is to test each change separately on identical tasks and compare patch quality.')],
           'sources':[s for section in sections for s in section['sources']]})
    article={'radar':'ai-engineering','language':language,'period':period,'hours':168 if weekly else 24,'fixture':True,
             'title':'AI Engineering — '+label(language,'еженедельный дайджест' if weekly else 'ежедневный дайджест','weekly digest' if weekly else 'daily digest'),
             'generated_at':'2026-12-02T00:00:00+00:00','mode':'demonstration','sections':sections,'material_count':2,
             'coverage':{'collection_requests_now':0},'coverage_note':label(language,'Демонстрация оформления. Реальных источников проверено: 0. Все материалы и ссылки — вымышленные примеры; это не новости за сегодня.','Presentation demonstration. Actual sources checked: 0. All materials and links are fictional examples, not current news.'),
             'omitted_material_count':0,'input_truncated':False}
    article['experiments']=[label(language,'Сравните одну задачу с общей инструкцией и с отдельными навыками. Используйте одинаковые тесты; запишите долю успешных проверок и расход контекста. Это предложение эксперимента, а не утверждение о результате.',
                                 'Compare one task using general instructions and separate skills. Use identical tests; record successful checks and context usage. This proposes an experiment, not a result.')]
    article['markdown']=render_markdown(article)
    return article


def save(app,radar,period='primary',language='ru'):
    key='demo-v1:'+radar+':'+period+':'+language
    old=app.con.execute('SELECT report,article FROM digest_articles WHERE cache_key=?',(key,)).fetchone()
    if old:return {'report_id':old[0],'article':json.loads(old[1]),'cached':True}
    article=example(period,language);article['radar']=radar
    with app.con:
        cur=app.con.execute('INSERT INTO reports(created_at,markdown) VALUES (?,?)',(article['generated_at'],article['markdown']))
        ident=cur.lastrowid
        app.con.execute('INSERT INTO digest_articles VALUES (?,?,?,?,?,?)',(ident,radar,period,language,key,json.dumps(article,ensure_ascii=False)))
        app.con.execute('INSERT INTO report_runs VALUES (?,?,?)',(ident,radar,'[]'))
    return {'report_id':ident,'article':article,'cached':False}
