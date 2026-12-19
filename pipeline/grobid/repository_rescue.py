"""Bounded public-repository fallback for tonight's inaccessible cited PDFs."""
import hashlib
from html.parser import HTMLParser
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import time
from urllib.parse import urljoin, urlparse
import urllib.request

import certifi
import overnight


class PDFLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]

    def handle_starttag(self, tag, attrs):
        fields=dict(attrs)
        if tag=='meta' and fields.get('name','').lower()=='citation_pdf_url':
            self.urls.append(fields.get('content',''))
        if tag=='a':
            href=fields.get('href','')
            if any(s in href.lower() for s in ['.pdf','/bitstreams/','/bitstream/','/download']):
                self.urls.append(href)


def public_url(url):
    p=urlparse(url)
    if p.scheme not in ('https','http') or not p.hostname or p.username or p.password:
        return False
    if p.hostname in ('localhost','127.0.0.1','::1') or p.hostname.endswith(('.local','.localhost')):
        return False
    try:
        return ipaddress.ip_address(p.hostname).is_global
    except ValueError:
        return True


def main():
    run=overnight.RUN
    output=run/'repository-rescue.json'
    outcomes=json.loads(output.read_text()) if output.exists() else []
    done={r['doi'] for r in outcomes}
    spec=importlib.util.spec_from_file_location('repository_acquisition',
        overnight.ROOT/'data/grobid/acquisition-20261118/acquire.py')
    acquisition=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(acquisition)
    # An updated verified CA bundle fixes incomplete system stores; verification stays enabled.
    context=ssl.create_default_context(cafile=certifi.where())
    def verified_open(request, **kwargs):
        overnight.allowed()
        kwargs['timeout']=min(kwargs.get('timeout',20),max(.1,overnight.END-time.time()))
        return urllib.request.urlopen(request,context=context,**kwargs)
    acquisition.urlopen=verified_open
    while time.time()<overnight.END:
        overnight.allowed()
        resultfile=run/'citation-acquisition/results.json'
        rows=json.loads(resultfile.read_text()) if resultfile.exists() else []
        for row in rows:
            overnight.allowed()
            if row['status']!='unavailable' or row['doi'] in done:
                continue
            metadata=run/'citation-acquisition'/(row['id']+'-openalex.json')
            if not metadata.exists():
                continue
            info=json.loads(metadata.read_text())
            landings=[x['landing_page_url'] for x in info.get('locations',[])
                if x.get('is_oa') and x.get('landing_page_url')
                and (x.get('source') or {}).get('type')=='repository'
                and not any(s in x['landing_page_url'] for s in ['pmc.ncbi.nlm.nih.gov','www.ncbi.nlm.nih.gov','europepmc.org'])]
            if not landings:
                continue
            urls=list(dict.fromkeys(landings))[:3]
            visited=set()
            result={'doi':row['doi'],'status':'unavailable',
                'problem':'No accessible identity-verified PDF in the public repository routes'}
            for url in urls:
                overnight.allowed()
                if len(visited)>=10:
                    break
                if url in visited or not public_url(url):
                    continue
                visited.add(url)
                try:
                    data,final,content_type=acquisition.get(url)
                    if not data.lstrip().startswith(b'%PDF-'):
                        text=data.decode('utf8',errors='ignore')
                        links=PDFLinks();links.feed(text)
                        for link in links.urls:
                            candidate=urljoin(final,link)
                            # Some DSpace pages incorrectly label a public bitstream with localhost.
                            # Use only the matching public file endpoint actually present in the page.
                            p=urlparse(candidate)
                            match=re.fullmatch(r'/bitstreams/([a-f0-9-]{36})/download',p.path)
                            if p.hostname=='localhost' and match:
                                suffix='/server/api/core/bitstreams/'+match[1]+'/content'
                                candidate=urlparse(final).scheme+'://'+urlparse(final).netloc+suffix
                                if candidate not in text:
                                    continue
                            if public_url(candidate):urls.append(candidate)
                        continue
                    pages,identity=acquisition.validate(data,row)
                    sha=hashlib.sha256(data).hexdigest()
                    target=overnight.worker.DEFAULT_INBOX/'zz_kfo_citations'/(row['id']+'.pdf')
                    if not target.exists():
                        part=run/(row['id']+'.repository.part')
                        part.write_bytes(data);os.chmod(part,0o600);part.replace(target)
                    elif hashlib.sha256(target.read_bytes()).hexdigest()!=sha:
                        raise ValueError('A different PDF already exists; no overwrite')
                    result={'doi':row['doi'],'status':'downloaded','pdf_path':str(target),
                        'sha256':sha,'pages':pages,'identity':identity,'source_url':final}
                    break
                except Exception:
                    continue
            outcomes.append(result);done.add(row['doi']);overnight.write(output,outcomes)
            overnight.write(run/'repository-rescue-progress.json',{
                'checked':len(outcomes),'downloaded':sum(x['status']=='downloaded' for x in outcomes),
                'updated_at':overnight.dt.datetime.now(overnight.dt.timezone.utc).isoformat()})
        progress=run/'citation-progress.json'
        if progress.exists() and json.loads(progress.read_text()).get('state')=='finished':
            return
        time.sleep(15)


if __name__=='__main__':
    main()
