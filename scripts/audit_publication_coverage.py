"""Rebuild the 92-person publication audit from retained evidence; no network."""
import json
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]

def audit():
    read=lambda name:json.loads((ROOT/name).read_text())
    seeds=read('presets/ai-engineering/people.yaml')['entries']
    previous={r['record_id']:r for r in read('docs/people-research-2026-12-02.json')['people_findings']}
    channels=read('presets/ai-engineering/channels.json')['entries']
    research=read('docs/review/source-strategy-research-2026-12-02.json')
    matrix={r['record_id']:r for r in read('docs/source-access-matrix.json')['records']}
    new_documents={d['url']:d for d in research['documents']}
    followup=read('docs/review/publication-research-2026-12-03.json')
    reviews={p['record_id']:p for p in followup['people']}
    new_documents.update({d['url']:d for b in followup['batches'] for d in b['documents']})
    baseline_ids={r['baseline_id'] for r in read('docs/review/original-inventory.json')['records'] if r['registry']=='people'}
    rows=[]
    for seed in seeds:
        ident='people:'+seed['id'];old=previous.get(ident,{})
        review=reviews.get(ident,{'review_status':'new_candidate_documentary_review','new_documents':[]})
        direct=[c for c in channels if ident in c['author_record_ids'] and c['adapter_id'] not in ('github_activity','releases')]
        leads={}
        for lead in old.get('publication_leads',[]):
            if 'url' in lead and urlsplit(lead['url']).hostname not in ('github.com','x.com','twitter.com'):
                leads[lead['url']]={**lead,'verification':'retained_lead_not_runtime_verified'}
        for ev in old.get('prior_evidence_reused',[]):
            url=ev.get('url','');host=urlsplit(url).hostname or ''
            if host not in ('github.com','x.com','twitter.com') and url:
                leads.setdefault(url,{'url':url,'verification':'retained_evidence_scope_only','evidence':ev.get('scope')})
        for ev in review.get('current_publication_evidence',[]):
            url=ev['url']
            leads.setdefault(url,{'url':url,'verification':'documentary_review_not_runtime_verified',
                                 'evidence':ev['finding']})
        for ev in matrix.get(ident,{}).get('validation_evidence',[]):
            if ev.get('url'):leads.setdefault(ev['url'],{'url':ev['url'],'verification':'documentary_review_not_runtime_verified','evidence':ev.get('scope')})
        for c in direct:
            leads[c['endpoint']]={'url':c['endpoint'],'verification':'identity_linked',
                'identity_evidence':c['identity_evidence'],'policy':c['access'],
                'mechanism':c['adapter_id'],'runtime':'implemented_unapproved_declaration',
                'free_access':'documented_public_no_key' if c['access']=='public_allowed' else 'policy_pending',
                'history_limit':'one page; complete history unverified','live_verified':False}
        for url,lead in leads.items():
            if url in new_documents:
                lead['current_research_evidence']=new_documents[url]
        def subset(test):return [url for url in leads if test(url)]
        eligible=[c['id'] for c in direct if c['access']=='public_allowed' and c['auth_required'] is False]
        rows.append({'id':seed['id'],'record_id':ident,'name':seed['name'],
            'original_record':ident in baseline_ids,
            'review_status':review['review_status'],
            'new_document_urls':review['new_documents'],
            'x_profile':seed.get('profile_url') if urlsplit(seed.get('profile_url','')).hostname in ('x.com','twitter.com') else None,'x_handle':seed.get('x_handle'),
            'x_collection':'reference_only_no_free_permitted_connector_verified',
            'personal_website_and_blog_leads':subset(lambda u: urlsplit(u).hostname not in ('www.youtube.com','youtube.com','ai.engineer','bsky.app','public.api.bsky.app') and not any(t in u for t in ('substack.com','newsletter','subscribe.','/feed','/rss','/atom'))),
            'rss_atom': [c['endpoint'] for c in direct if c['adapter_id'] in ('feed','rss','atom','json_feed')],
            'newsletters':subset(lambda u:any(t in u for t in ('substack.com','newsletter','subscribe.','registerspill.'))),
            'other_platforms':subset(lambda u:any(t in u for t in ('youtube.com','bsky.app','ai.engineer','mastodon','/talk'))),
            'original_publication_channels':direct,'known_publication_leads':list(leads.values()),
            'coverage_class':'partial_original_author' if eligible else 'publication_leads_policy_pending' if leads else 'no_verified_free_original_publication_channel',
            'eligible_original_publication_channels':eligible,
            'github_activity_only_channels':[c['id'] for c in channels if ident in c['author_record_ids'] and c['adapter_id']=='github_activity'],
            'limitations':['No complete X or publication history coverage.','No new endpoint live smoke; fixtures are not reachability evidence.',
                'Unlisted platforms are not researched/verified, not proven absent.','Pending leads must establish identity, content, exact endpoint, policy and runtime approval.']})
    return {'schema_version':1,'checked_on':'2026-12-03','people':rows,
            'totals':{'original_people':len(baseline_ids),'preset_people':len(rows),'new_people':len(rows)-len(baseline_ids),'people_with_eligible_original_publications':sum(bool(r['eligible_original_publication_channels']) for r in rows)},
            'scope':'Retained evidence audit plus explicitly documented follow-up. No GitHub activity counted as publication coverage; no exhaustive discovery claim.'}

if __name__=='__main__':
    target=ROOT/'docs/review/original-publication-coverage-2026-12-03.json'
    target.write_text(json.dumps(audit(),ensure_ascii=False,indent=2)+'\n')
    print(target)
