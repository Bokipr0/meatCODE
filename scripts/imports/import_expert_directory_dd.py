"""Import the owner-supplied DD directory into existing expert categories only.
Default is a read-only dry run. --apply requires the confirmed import scope.
No secrets, contact details or inferred relevance/proficiency scores are created.
"""
import argparse, hashlib, json, re, unicodedata
from pathlib import Path
import openpyxl
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import dotenv_values

# Workbook row -> existing field enum, existing org enum, existing topic slugs, rationale.
# Topic connections are editorial annotations in keywords/notes, not Dimensions metadata.
MAP = {
6: ('food_science','company',[], 'Food product development and emulsion applications support general food science.'),
7: ('other','academy',['genomics'], 'Plant pathogen molecular biology is adjacent expertise; no specific food-protein specialism is established.'),
8: ('other','academy',['genomics'], 'Crop genomics and biotechnology support the existing Genomics topic, without implying food formulation expertise.'),
9: ('plant_protein','academy',['plant_based_proteins','peptide','sensory_analysis'], 'Emerging protein chemistry and sensory evaluation connect proteins, peptides and sensory analysis.'),
10: ('food_science','company',['processing'], 'Sustainable food engineering and processing fit general food science.'),
11: ('food_science','company',['processing'], 'Microalgal extraction and ingredient emulsions support food processing; current title remains qualified.'),
12: ('food_science','company',[], 'Verified food-engineering background supports the broad category; narrower technical remit is unconfirmed.'),
13: ('food_science','academy',[], 'Plant-food chemistry and nutrition support general food science, not a specific flavor mechanism.'),
14: ('other','company',[], 'Ingredient supply is a commercial remit; the source does not establish an individual scientific specialism.'),
15: ('sensory_science','company',['sensory_analysis','genomics'], 'Odor perception and olfaction genomics connect sensory science and genetics.'),
16: ('food_science','company',['processing'], 'Dairy innovation and food technology support food science and processing.'),
17: ('plant_protein','company',['meat_analogs','plant_based_proteins','processing'], 'Plant-based meat manufacturing connects alternative proteins and processing; no flavor-chemistry claim is added.'),
18: ('plant_protein','academy',['plant_based_proteins','processing'], 'Alternative-protein structuring and protein/lipid processing fit plant-protein technology.'),
19: ('food_science','academy',['processing'], 'Cereal raw materials, malting and ingredient quality fit food processing; fermentation expertise is not assumed.'),
20: ('food_science','company',['processing'], 'Dairy process development is general food technology.'),
21: ('sensory_science','academy',['sensory_analysis','consumer_panel_topic'], 'Food perception, liking and choice support sensory and consumer analysis.'),
22: ('other','company',[], 'Innovation scale-up and commercialisation are recorded as professional remit, not scientific proficiency.'),
23: ('cell_culture','academy',['modeling'], 'Cell-culture modelling and biological process engineering support cell culture and modelling; cultivated meat is not explicitly claimed.'),
24: ('flavor_chemistry','academy',['sensory_analysis','metabolomics_topic'], 'Sensory-active food metabolites connect taste chemistry, molecular sensory science and metabolite analysis.'),
25: ('sensory_science','company',['sensory_analysis'], 'Oral physiology, mouthfeel and taste/smell modification support sensory science.'),
26: ('plant_protein','academy',['plant_based_proteins','meat_analogs','processing'], 'Protein extraction, extrusion and meat-analogue matrices directly support plant-protein processing.'),
27: ('sensory_science','academy',['sensory_analysis','consumer_panel_topic'], 'Taste perception and consumer acceptability support sensory/consumer evaluation.'),
28: ('other','academy',[], 'RNA regulation is biochemistry; food-protein expertise is expressly unconfirmed.'),
29: ('other','academy',['genomics'], 'Crop genetics and hemp breeding fit Genomics; a food-science specialism is not implied.'),
30: ('other','academy',['ai_ml'], 'Crop phenotyping and machine learning connect the existing AI / ML topic, without asserting flavor-model expertise.'),
31: ('other','ngo_gov',[], 'Pulse industry coordination is a professional network remit, not evidence of food-protein research expertise.'),
32: ('flavor_chemistry','academy',['maillard','modulators','bitter_blockers','matrix_interactions'], 'Explicit Maillard chemistry, bitterness and flavor delivery support these existing flavor topics.'),
33: ('food_science','academy',['processing','sensory_analysis'], 'Grain carbohydrates, processing and sensory evaluation support food science and carbohydrate topics.'),
34: ('analytical_chemistry','academy',['matrix_interactions'], 'Analytical grain chemistry and starch-protein-lipid interactions support analytical chemistry and matrix interactions.'),
35: ('other','academy',['genomics'], 'Pea cultivar breeding is crop genetics, not proof of protein-ingredient functionality expertise.'),
36: ('other','academy',['genomics'], 'Forage breeding and genomic selection connect Genomics, with no food-specific claim added.'),
37: ('flavor_chemistry','academy',['modulators'], 'Flavor-active natural products and taste modulation directly support flavor chemistry.'),
38: ('sensory_science','company',['sensory_analysis','consumer_panel_topic'], 'Sensory/consumer research leadership fits the field; no individual laboratory-method proficiency is asserted.'),
39: ('food_science','company',['processing'], 'Grain milling, baking and ingredient quality fit food science and processing.'),
40: ('plant_protein','company',['plant_based_proteins','meat_analogs','processing'], 'Alternative-protein R&D and ingredient optimisation support plant-protein product development.'),
41: ('analytical_chemistry','academy',['proteomics_topic','metabolomics_topic','gcms_topic','lcms_topic'], 'The source explicitly lists proteomics, metabolomics, UHPLC-MS and GC-MS.'),
42: ('sensory_science','academy',['sensory_analysis','consumer_panel_topic','matrix_interactions'], 'Sensory acceptance and food-structure/flavor interactions support sensory science and matrix interactions.'),
43: ('other','academy',['genomics'], 'Plant stress molecular biology and genomics are adjacent methods expertise.'),
44: ('other','company',[], 'Ingredient commercialisation is documented; a narrower scientific specialty is not established.'),
45: ('food_science','academy',[], 'Alternative-protein R&D and academic-industry innovation support general food science; a particular protein source or process is not assumed.'),
46: ('other','academy',['genomics'], 'Crop genomics and quantitative genetics fit the existing Genomics topic.'),
47: ('other','ngo_gov',[], 'Pulse market development is professional industry leadership, not an established scientific specialism.'),
48: ('cell_culture','academy',['genomics'], 'CRISPR screening and stem-cell differentiation support cell engineering and genetics; current appointment remains qualified.'),
49: ('plant_protein','company',['plant_based_proteins','processing'], 'Protein ingredient functionality and process development support plant-protein ingredients.'),
50: ('flavor_chemistry','ngo_gov',['sensory_analysis'], 'Key fruit-aroma compounds and sensory quality support flavor chemistry; exact job title remains unconfirmed.'),
51: ('fermentation','academy',['fermentation_topic','processing'], 'Food-grade solid-state fermentation and by-product upcycling directly support fermentation.'),
52: ('flavor_chemistry','academy',['meat_analogs','sensory_analysis','omics'], 'Seafood/analogue flavor compounds, sensory science and multi-omics connect these existing topics.'),
53: ('plant_protein','academy',['plant_based_proteins','processing'], 'Plant-protein thermal processing and off-taste removal connect protein processing and off-note mitigation; removal is not necessarily masking.'),
54: ('fermentation','academy',[], 'Engineering biology and microbial biomanufacturing support fermentation; food-grade precision fermentation is not explicitly established.'),
55: ('fermentation','academy',['fermentation_topic'], 'Explicit yeast and bacterial food fermentation supports the existing fermentation topic.'),
56: ('flavor_chemistry','academy',['sensory_analysis','matrix_interactions'], 'Instrumental/sensory flavor analysis and physical chemistry of flavor systems support these connections.'),
57: ('plant_protein','company',['plant_based_proteins'], 'Plant proteins and ingredient innovation support plant-protein applications, with flavor science retained in keywords.'),
58: ('flavor_chemistry','academy',[], 'Food aroma chemistry is explicit; no particular analytical method is assumed.'),
59: ('other','company',['genomics'], 'Dry-pea breeding connects crop genetics; business commercialisation does not establish protein-formulation expertise.'),
60: ('cell_culture','company',['cultivated_meat'], 'Cell differentiation and cultivated seafood directly connect cell culture and the existing cultivated/cell-based meat topic.'),
61: ('flavor_chemistry','academy',[], 'Flavor chemistry and off-flavor mitigation are explicit; no unlisted mitigation method is assumed.'),
62: ('other','company',[], 'Organic-ingredient business leadership is documented but individual scientific specialism is not.'),
63: ('food_science','ngo_gov',['processing'], 'Food process engineering and knowledge transfer support food science and processing.'),
64: ('other','academy',[], 'Biochemistry research is documented without enough detail for a narrower food category.'),
65: ('other','ngo_gov',['oil_chemistry'], 'Plant lipid metabolism and seed-oil composition connect oil chemistry; food-flavor specialism is not assumed.'),
66: ('analytical_chemistry','academy',['modeling'], 'Analytical toxicology and risk-assessment modelling support analytical chemistry; food expertise is not implied.'),
67: ('flavor_chemistry','academy',['sulfur_chemistry','sensory_analysis'], 'Food odorants, organosulfur aroma and molecular sensory analysis directly support these flavor topics.'),
68: ('food_science','academy',[], 'Grain-based foods and food-systems research leadership support general food science.'),
69: ('flavor_chemistry','academy',['processing'], 'Aroma formation and changes in processing/storage support flavor chemistry; a particular reaction pathway is not assumed.'),
70: ('other','academy',['genomics'], 'Legume crop physiology and genomics-assisted breeding fit Genomics, not necessarily protein functionality.'),
71: ('other','company',['processing'], 'Industrial-hemp processing is documented; general processing is adjacent and not a claim of meat processing expertise.'),
72: ('food_science','company',[], 'Fondue development and dairy R&D support general food science; historical role qualification is retained.'),
73: ('other','academy',['genomics'], 'Melon genetics and SNP-array work support the existing Genomics topic.'),
74: ('flavor_chemistry','company',['flavor_house'], 'Flavor creation and aroma-active volatiles at Kerry support flavor chemistry and the flavor-house topic.'),
75: ('plant_protein','academy',['plant_based_proteins','meat_analogs'], 'Plant-based food innovation and food-protein production directly support plant proteins and meat analogues; dual Stanford/Impossible affiliation is preserved.'),
76: ('analytical_chemistry','academy',[], 'Trace-substance analytical/environmental chemistry supports analytical chemistry without adding a food-specific specialty.'),
77: ('analytical_chemistry','academy',['chromatography'], 'Multidimensional gas chromatography directly supports the existing Chromatography topic; GC-MS is not assumed.'),
78: ('food_science','company',['processing'], 'Dairy technology and cheese thermophysical characterisation support food science and processing.'),
79: ('meat_science','academy',['processing','plant_based_proteins','matrix_interactions'], 'Meat processing, pulse ingredients and fat-replacement emulsions support meat science with protein/matrix connections.'),
80: ('sensory_science','company',['sensory_analysis','consumer_panel_topic'], 'Sensory/consumer research leadership fits the field, with technical-detail limitations retained.'),
81: ('food_science','academy',['processing'], 'Food bioprocessing, preservation and by-product valorisation support food science; techno-economics is retained in keywords.'),
82: ('cell_culture','academy',['cultivated_meat','plant_based_proteins','fermentation_topic'], 'Cellular agriculture, cultivated seafood, alternative proteins and fermentation directly support these topics.'),
83: ('sensory_science','company',['sensory_analysis','modeling'], 'Olfaction psychophysics and computational odor representations support sensory science and modelling.'),
84: ('other','company',[], 'Ingredient sourcing and manufacturing supply chains are documented professional remit; no scientific specialty is inferred.'),
85: ('other','academy',[], 'Agronomy and irrigation are outside the narrower food research categories; retain specific expertise as text.'),
86: ('food_science','company',[], 'Pasta product development and food technology support general food science, with historical-employment caveat preserved.'),
87: ('sensory_science','academy',['sensory_analysis','modeling'], 'Flavor perception, psychophysics and computational sensory methods support sensory science and modelling.'),
88: ('fermentation','academy',['fermentation_topic'], 'Microbial metabolic engineering and food biomanufacturing support fermentation; no specific precision-fermented ingredient is assumed.'),
89: ('food_science','company',['processing'], 'Biological ingredient extraction and by-product valorisation support general food processing; self-authored evidence qualification is retained.'),
90: ('food_science','academy',['processing','plant_based_proteins'], 'Advanced food processing and alternative-protein manufacturing support food science with protein connections.'),
91: ('plant_protein','academy',['plant_based_proteins','processing'], 'Plant-protein concentrates and dry fractionation directly support plant-protein processing.'),
92: ('other','academy',['genomics'], 'Legume genetics and phenotyping connect Genomics; food formulation expertise is not implied.'),
93: ('cell_culture','company',['cultivated_meat','genomics'], 'Genomics and cultivated-seafood bioinformatics connect cell-based food production and genetics; not a claim of wet-lab cell culture proficiency.'),
94: ('other','academy',[], 'Soft biomimetic materials are adjacent engineering; a direct flavor or food application is not established.'),
95: ('plant_protein','academy',['plant_based_proteins','processing'], 'Plant-protein extraction and food technology directly support plant proteins and processing.'),
96: ('plant_protein','company',['plant_based_proteins','matrix_interactions'], 'Plant-protein product development and emulsion applications support plant proteins and matrix interactions.'),
97: ('flavor_chemistry','academy',['gc_olfactometry','sensory_analysis','processing'], 'Key odorants, explicit GC-olfactometry and aroma changes during processing support these topics.'),
98: ('sensory_science','academy',['sensory_analysis','processing','fermentation_topic'], 'Explicit sensory science, non-thermal processing and fermentation support these connections.'),
99: ('meat_science','academy',['processing'], 'Seafood chemistry, meat quality and fish-product development fit meat science and processing.'),
100: ('plant_protein','company',['plant_based_proteins','processing'], 'Plant-protein microparticulation and reduced-fat food development support plant-protein processing; historical expertise evidence remains qualified.'),
101: ('flavor_chemistry','academy',['gcms_topic','sensory_analysis'], 'Explicit volatile aroma analysis, GC-MS and sensory quality support these topics.'),
102: ('other','ngo_gov',['genomics'], 'Hemp genetic resources and breeding connect Genomics, without implying food-protein specialism.'),
103: ('plant_protein','academy',['plant_based_proteins','processing','sensory_analysis'], 'Protein extraction/modification and sensory/functional properties directly support plant-protein processing.'),
104: ('flavor_chemistry','academy',[], 'Food odorant and aroma research supports flavor chemistry; database involvement does not establish a particular analytical method.'),
105: ('plant_protein','company',['plant_based_proteins','processing'], 'Pulse fractionation and alternative-protein processing directly support plant proteins and processing.'),
106: ('food_science',None,['processing','matrix_interactions'], 'Starch structure, grain-protein interactions and extrusion fit food processing; conflicting/historical affiliations prevent a firm organization-type assignment.'),
107: ('other','academy',[], 'Plant intracellular transport and glycosylation are adjacent molecular biology, not an established food-flavor specialty.'),
}
EXISTING = {21:1800,24:1864,32:1799,37:1797,42:1585,56:1822}


def normalize(value):
    return re.sub(r'[^a-z0-9]','',unicodedata.normalize('NFKD',value or '').encode('ascii','ignore').decode().lower())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook',type=Path)
    parser.add_argument('--env',type=Path,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    wb=openpyxl.load_workbook(args.workbook,read_only=True,data_only=True)
    rows=list(wb['Experts'].values)
    assert tuple(rows[4])==('Name','Affiliation','Professional role','Expertise area','Relevant expertise','Public profile / evidence URL','Additional public source URL','Verification status','Verification notes')
    assert len(rows)==107 and len(MAP)==102
    source_sha=hashlib.sha256(args.workbook.read_bytes()).hexdigest()
    assert source_sha=='b1720eac353944445a8eea3525cd4bcb07f5b9fad7a0147518bd84b102cf9c98', 'Workbook changed; re-review mappings before importing'
    conn=psycopg2.connect(dotenv_values(args.env)['DATABASE_URL'],connect_timeout=20)
    conn.autocommit=False
    if not args.apply:conn.set_session(readonly=True)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if args.apply:
                cur.execute("SET LOCAL lock_timeout='10s'")
                cur.execute('LOCK TABLE experts IN SHARE ROW EXCLUSIVE MODE')
            cur.execute('SELECT * FROM experts ORDER BY id')
            before={r['id']:dict(r) for r in cur.fetchall()}
            cur.execute("SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid=e.enumtypid WHERE t.typname='research_field'")
            fields={r['enumlabel'] for r in cur.fetchall()}
            cur.execute('SELECT slug,name FROM topics')
            topics={r['slug']:r['name'] for r in cur.fetchall()}
            cur.execute('SELECT id,name FROM organizations')
            organizations={normalize(r['name']):r['id'] for r in cur.fetchall()}
            normalized={}
            for r in before.values():normalized.setdefault(normalize(r['name']),[]).append(r['id'])
            stats={'inserted':0,'enriched':0,'unchanged':0,'held_unresolved':6,'category_counts':{},'source_sha256':source_sha,'database':'neondb','table':'public.experts'}
            changed_ids=set();new_ids=set()
            for row_num in sorted(MAP):
                name,affiliation,role,area,expertise,url,extra,status,verification=rows[row_num-1]
                assert name and affiliation and expertise and url and str(url).startswith('https://')
                field,org,slugs,reason=MAP[row_num]
                assert field in fields and org in (None,'academy','company','ngo_gov','culinary')
                assert all(s in topics for s in slugs)
                # No masking claim for off-taste removal; no modelling claim for unspecified materials research.
                assert status in ('Public record','Check details')
                marker='DD directory '+source_sha[:16]+' row '+str(row_num)
                topic_names=[topics[s] for s in slugs]
                annotation={'import':marker,'source_file':args.workbook.name,'source_sha256':source_sha,'source_sheet':'Experts','source_row':row_num,'source_checked_on':'2026-11-01','professional_role':role,'expertise_area':area,'public_sources':[u for u in (url,extra) if u],'verification_status':status,'verification_notes':verification,'classification_rationale':reason,'existing_topic_connections':[{'slug':s,'name':topics[s]} for s in slugs],'classification_kind':'editorial mapping of supplied workbook; not independently reverified; not a relevance/proficiency score'}
                notes=json.dumps(annotation,ensure_ascii=False)
                keywords='; '.join(dict.fromkeys([area]+topic_names))
                linkedin=next((u for u in (url,extra) if u and re.match(r'^https://([a-z]+\.)?linkedin\.com/(in|posts)/',u)),None)
                # A LinkedIn post is evidence, not an individual profile URL.
                if linkedin and '/in/' not in linkedin:linkedin=None
                gaps=('Workbook verification: '+verification) if verification else None
                org_id=organizations.get(normalize(affiliation))
                if affiliation=='Kerry':org_id=organizations.get(normalize('Kerry Group'))
                existing_id=EXISTING.get(row_num)
                matches=normalized.get(normalize(name),[])
                if existing_id:
                    assert existing_id in before
                    assert normalize(before[existing_id]['name']) in (normalize(name),normalize('Heather Smyth'),normalize('Keith Cadwallader'))
                    assert not matches or matches==[existing_id]
                elif matches:
                    assert len(matches)==1, 'Ambiguous duplicate: '+name
                    existing_id=matches[0]
                values={'affiliation':affiliation,'research_field':field,'org_type':org,'organization_id':org_id,'key_research':expertise,'keywords':keywords,'linkedin_url':linkedin,'knowledge_gaps':gaps}
                if existing_id:
                    old=before[existing_id]
                    if marker in (old['notes'] or ''):stats['unchanged']+=1;continue
                    missing={k:v for k,v in values.items() if v is not None and (old[k] is None or (isinstance(old[k],str) and not old[k].strip()))}
                    missing['notes']=(old['notes']+'\n\n' if old['notes'] else '')+notes
                    # Append provenance/rationale without removing existing note content.
                    if args.apply and missing:
                        cols=list(missing)
                        cur.execute('UPDATE experts SET '+', '.join(k+'=%s' for k in cols)+', updated_at=now() WHERE id=%s',list(missing.values())+[existing_id])
                        assert cur.rowcount==1
                    if missing:stats['enriched']+=1;changed_ids.add(existing_id)
                    else:stats['unchanged']+=1
                else:
                    values={'name':name,**values,'notes':notes,'outreach_status':'not_contacted'}
                    if args.apply:
                        cols=list(values);cur.execute('INSERT INTO experts ('+', '.join(cols)+') VALUES ('+', '.join(['%s']*len(cols))+') RETURNING id',list(values.values()))
                        new_id=cur.fetchone()['id'];new_ids.add(new_id)
                    stats['inserted']+=1
                stats['category_counts'][field]=stats['category_counts'].get(field,0)+1
            if args.apply:
                cur.execute('SELECT * FROM experts ORDER BY id')
                after={r['id']:dict(r) for r in cur.fetchall()}
                assert len(after)==len(before)+stats['inserted']
                for ident,old in before.items():
                    if ident not in changed_ids:assert after[ident]==old,'Unrelated existing row changed'
                    else:
                        for k,v in old.items():
                            if k=='updated_at':continue
                            if k=='notes':
                                assert after[ident][k].startswith(v or '')
                                continue
                            if v is not None and (not isinstance(v,str) or v.strip()):assert after[ident][k]==v,'Existing populated field overwritten'
                for ident in changed_ids|new_ids:
                    assert source_sha in after[ident]['notes']
                for ident in new_ids:
                    record=after[ident];assert record['relevance_score'] is None and record['email'] is None and record['trust_tier'] is None
                    assert record['research_field'] in fields and record['outreach_status']=='not_contacted'
                stats['verified_total_experts']=len(after)
                stats['new_expert_ids']=sorted(new_ids)
                conn.commit()
            else:conn.rollback()
            print(json.dumps(stats,ensure_ascii=False,indent=2))
    except Exception:
        conn.rollback();raise
    finally:conn.close()

if __name__=='__main__':main()
