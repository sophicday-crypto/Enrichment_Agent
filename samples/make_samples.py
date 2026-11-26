import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from sophic_agent.schema import CANONICAL_COLUMNS
from sophic_agent.ingest import combine_frames
from sophic_agent.enrich import auto_map, standardize, enrich

# ---- company master (Apollo-side facts) ----
C = {
 "A": dict(n="Acme Industrial Pvt Ltd", d="acmeindustrial.com", emp="1200", rev="$85M", ind="Industrial Machinery Manufacturing", addr="Plot 14, Hinjewadi Phase 2", city="Pune", st="Maharashtra", co="India", zip="411057", ph="+91 20 4000 1100"),
 "B": dict(n="Brightwave Technologies Inc", d="brightwave.io", emp="310", rev="42000000", ind="Software Development", addr="500 W 2nd St", city="Austin", st="Texas", co="United States", zip="78701", ph="+1 512 555 0140"),
 "C": dict(n="Cedar Health Systems", d="cedarhealth.com", emp="4500", rev="1200000000", ind="Hospitals & Health Care", addr="88 Lakeshore Dr", city="Chicago", st="Illinois", co="United States", zip="60601", ph="+1 312 555 0188"),
 "D": dict(n="Delta Logistics LLC", d="deltalogistics.com", emp="95", rev="18000000", ind="Transportation & Logistics", addr="1200 Harbor Blvd", city="Houston", st="Texas", co="United States", zip="77002", ph="+1 713 555 0120"),
 "E": dict(n="Evergreen Foods Inc", d="evergreenfoods.com", emp="28", rev="4500000", ind="Food Production", addr="17 Orchard Rd", city="Portland", st="Oregon", co="United States", zip="97204", ph="+1 503 555 0117"),
 "F": dict(n="Fusion Energy Corp", d="fusionenergy.com", emp="12000", rev="3500000000", ind="Renewables & Environment", addr="1 Energy Plaza", city="Denver", st="Colorado", co="United States", zip="80202", ph="+1 303 555 0101"),
 "H": dict(n="Helix Biotech", d="helixbio.com", emp="640", rev="150000000", ind="Biotechnology", addr="75 Kendall Sq", city="Cambridge", st="Massachusetts", co="United States", zip="02142", ph="+1 617 555 0175"),
 "I": dict(n="Ionic Finance Ltd", d="ionicfinance.com", emp="210", rev="60000000", ind="Financial Services", addr="30 Canary Wharf", city="London", st="England", co="United Kingdom", zip="E14 5AB", ph="+44 20 7946 0030"),
 "K": dict(n="Kappa Aerospace", d="kappaaero.com", emp="7800", rev="2100000000", ind="Aviation & Aerospace", addr="900 Boeing Way", city="Seattle", st="Washington", co="United States", zip="98108", ph="+1 206 555 0900"),
 "L": dict(n="Lumen Media Group", d="lumenmedia.com", emp="45", rev="7000000", ind="Media Production", addr="12 Sunset Blvd", city="Los Angeles", st="California", co="United States", zip="90028", ph="+1 323 555 0112"),
}
# (company, first, last, title, email, status, seniority, dept, direct phone, mobile, personal city)
P = [
 ("A","Rohan","Mehta","Chief Executive Officer","rohan.mehta@acmeindustrial.com","Verified","C suite","Executive","+91 98220 11001",""),
 ("A","Priya","Nair","VP Operations","priya.nair@acmeindustrial.com","Verified","Vp","Operations","","+91 98220 11002"),
 ("A","Arjun","Desai","IT Manager","arjun.desai@acmeindustrial.com","Verified","Manager","Information Technology","+91 98220 11003",""),
 ("A","Sneha","Kulkarni","Head of Finance","","","Head","Finance","",""),
 ("B","Emily","Carter","Chief Technology Officer","emily.carter@brightwave.io","Verified","C suite","Engineering","+1 512 555 0141",""),
 ("B","Mark","Liu","Director of Engineering","mark.liu@brightwave.io","Verified","Director","Engineering","",""),
 ("B","Sara","Patel","Marketing Manager","sara.patel@brightwave.io","Verified","Manager","Marketing","",""),
 ("B","Tom","Reed","Sales Director","","","Director","Sales","",""),
 ("B","Jake","Moore","Account Executive","jake.moore88@gmail.com","Likely to engage","Entry","Sales","",""),
 ("C","Linda","Park","Chief Medical Officer","lpark@cedarhealth.com","Verified","C suite","Medical & Health","+1 312 555 0190",""),
 ("C","Kevin","Ortiz","IT Director","kortiz@cedarhealth.com","Verified","Director","Information Technology","",""),
 ("C","Hannah","Wells","HR Manager","hwells@cedarhealth.com","Verified","Manager","Human Resources","",""),
 ("C","Omar","Haddad","Procurement Manager","","","Manager","Operations","",""),
 ("D","Carlos","Mendez","Founder & CEO","carlos@deltalogistics.com","Verified","Founder","Executive","+1 713 555 0121",""),
 ("D","Nina","Ross","Operations Manager","info@deltalogistics.com","Verified","Manager","Operations","",""),
 ("D","Paul","Grant","Finance Manager","paul.grant@delta-logistics.net","Verified","Manager","Finance","",""),
 ("E","Grace","Hill","Owner","grace@evergreenfoods.com","Verified","Owner","Executive","+1 503 555 0118",""),
 ("E","Ben","Cole","Sales Manager","ben@evergreenfoods.com","Verified","Manager","Sales","",""),
 ("F","Ravi","Shah","VP Engineering","ravi.shah@fusionenergy.com","Verified","Vp","Engineering","+1 303 555 0102",""),
 ("F","Julia","Stone","Chief Financial Officer","julia.stone@fusionenergy.com","Verified","C suite","Finance","",""),
 ("F","Mike","Dunn","IT Manager","mike.dunn@fusionenergy.com","Verified","Manager","Information Technology","",""),
 ("F","Alex","Kim","Marketing Director","","","Director","Marketing","",""),
 ("H","Aisha","Rahman","Chief Scientific Officer","aisha.rahman@helixbio.com","Verified","C suite","Research","+1 617 555 0176",""),
 ("H","Peter","Wong","Director of Operations","peter.wong@helixbio.com","Verified","Director","Operations","",""),
 ("I","Oliver","Grey","Managing Director","o.grey@ionicfinance.com","Verified","C suite","Executive","+44 20 7946 0031",""),
 ("I","Emma","Clarke","Head of Marketing","e.clarke@ionicfinance.com","Verified","Head","Marketing","",""),
 ("I","Sam","Patel","Senior Software Engineer","s.patel@ionicfinance.com","Verified","Senior","Engineering","",""),
 ("K","Diana","Cruz","VP Sales","diana.cruz@kappaaero.com","Verified","Vp","Sales","+1 206 555 0901",""),
 ("K","Frank","Li","Procurement Director","frank.li@kappaaero.com","Verified","Director","Operations","",""),
 ("L","Zoe","Park","Chief Executive Officer","zoe@lumenmedia.com","Verified","C suite","Executive","+1 323 555 0113",""),
]
ap_rows = []
for k,f,l,t,e,s,sen,dep,ph,mob in P:
    c = C[k]
    ap_rows.append({"First Name":f,"Last Name":l,"Title":t,"Company Name":c["n"],"Email":e,"Email Status":s,
        "Seniority":sen,"Departments":dep,"Work Direct Phone":ph,"Mobile Phone":mob,"# Employees":c["emp"],
        "Industry":c["ind"],"Person Linkedin Url":f"https://www.linkedin.com/in/{f.lower()}-{l.lower()}",
        "Website":"" if k=="E" and f=="Ben" else c["d"], "Company Linkedin Url":f"https://www.linkedin.com/company/{c['d'].split('.')[0]}",
        "City":c["city"],"State":c["st"],"Country":c["co"],"Company Address":c["addr"],"Company City":c["city"],
        "Company State":c["st"],"Company Country":c["co"],"Company Postal Code":c["zip"],"Company Phone":c["ph"],"Annual Revenue":c["rev"]})
apollo = pd.DataFrame(ap_rows)

# ---- Our DB: 23 columns, partially filled, some contacts also in Apollo ----
def dbrow(**kw):
    r = {c:"" for c in CANONICAL_COLUMNS}; r.update(kw); return r
db = pd.DataFrame([
 dbrow(**{"Extra Field":"Trade show 2025","Company Name":"Acme Industrial Private Limited","First Name":"Rohan","Last Name":"Mehta","Job Title":"CEO","Email":"rohan.mehta@acmeindustrial.com","Website":"https://www.acmeindustrial.com","Industry":"Manufacturing","Country":"India"}),
 dbrow(**{"Company Name":"Acme Industrial Private Limited","First Name":"Priya","Last Name":"Nair","Email":"priya.nair@acmeindustrial.com","Website":"acmeindustrial.com","Country":"India"}),
 dbrow(**{"Company Name":"Brightwave Technologies","First Name":"Emily","Last Name":"Carter","Job Title":"CTO","Email":"emily.carter@brightwave.io","Website":"brightwave.io","Industry":"Software","City":"Austin"}),
 dbrow(**{"Company Name":"Brightwave Technologies","First Name":"Mark","Last Name":"Liu","Website":"brightwave.io"}),
 dbrow(**{"Company Name":"Cedar Health Systems","First Name":"Linda","Last Name":"Park","Email":"lpark@cedarhealth.com","Website":"cedarhealth.com","Country":"United States"}),
 dbrow(**{"Company Name":"Delta Logistics LLC","First Name":"Carlos","Last Name":"Mendez","Job Title":"CEO","Email":"carlos@deltalogistics.com","Website":"deltalogistics.com","Country":"United States"}),
 dbrow(**{"Extra Field":"Webinar lead","Company Name":"Evergreen Foods","First Name":"Grace","Last Name":"Hill","Email":"grace@evergreenfoods.com","Country":"United States"}),
 dbrow(**{"Company Name":"Fusion Energy Corporation","First Name":"Ravi","Last Name":"Shah","Email":"ravi.shah@fusionenergy.com","Website":"fusionenergy.com"}),
 dbrow(**{"Company Name":"Helix Biotech","First Name":"Aisha","Last Name":"Rahman","Job Title":"CSO","Email":"aisha.rahman@helixbio.com","Website":"helixbio.com","Country":"United States"}),
 dbrow(**{"Company Name":"Helix Biotech","First Name":"Victor","Last Name":"Hale","Job Title":"Lab Manager","Email":"victor.hale@helixbio.com","Website":"helixbio.com","Country":"United States"}),
 dbrow(**{"Company Name":"Ionic Finance Limited","First Name":"Oliver","Last Name":"Grey","Email":"o.grey@ionicfinance.com","Website":"ionicfinance.com","Country":"United Kingdom"}),
 dbrow(**{"Company Name":"Gamma Retail Ltd","First Name":"Nora","Last Name":"Singh","Job Title":"Store Operations Head","Email":"nora.singh@gammaretail.com","Website":"gammaretail.com","Industry":"Retail","Country":"India","City":"Mumbai","State":"Maharashtra"}),
 dbrow(**{"Company Name":"Jade Consulting","Website":"jadeconsulting.com","Industry":"Consulting","Country":"United States"}),
])

def style(path):
    wb = load_workbook(path)
    for ws in wb:
        for cell in ws[1]:
            cell.font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
            cell.fill = PatternFill("solid", fgColor="1F3864")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        for row in ws.iter_rows(min_row=2):
            for cell in row: cell.font = Font(name="Arial", size=10)
        for i, col in enumerate(ws.columns, 1):
            w = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[get_column_letter(i)].width = min(max(w + 2, 10), 42)
        ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    wb.save(path)

out = "/mnt/user-data/outputs/"
db.to_excel(out+"Sample_Our_DB.xlsx", index=False, sheet_name="Our DB")
apollo.to_excel(out+"Sample_Apollo.xlsx", index=False, sheet_name="Apollo")
style(out+"Sample_Our_DB.xlsx"); style(out+"Sample_Apollo.xlsx")

# ---- run the real model on the two files ----
class F:
    def __init__(s, p): s.name=p.split("/")[-1]; s._b=open(p,"rb").read()
    def getvalue(s): return s._b
dr,_ = combine_frames([F(out+"Sample_Our_DB.xlsx")]); ar,_ = combine_frames([F(out+"Sample_Apollo.xlsx")])
dm = auto_map([c for c in dr.columns if not c.startswith("__")]); am = auto_map([c for c in ar.columns if not c.startswith("__")])
res = enrich(standardize(dr, dm), standardize(ar, am))
with pd.ExcelWriter(out+"Sample_Enriched_Output.xlsx", engine="openpyxl") as w:
    for n, df in res.items(): df.to_excel(w, sheet_name=n[:31], index=False)
style(out+"Sample_Enriched_Output.xlsx")
e = res["Enriched Contacts"]
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 28)
print(len(db), "DB rows,", len(apollo), "Apollo rows ->", len(e), "output rows")
print(e["Match Status"].value_counts().to_string())
print(e[["First Name","Last Name","Company Name","Email","Email Type","Inferred Email (unverified)","Employee Size","Employee Category","Revenue Category","City","State","Level","Match Status"]].to_string())
for n in ("DB Company Only","Field Conflicts","Email Pattern Audit"): print("\n##", n); print(res[n].to_string())
