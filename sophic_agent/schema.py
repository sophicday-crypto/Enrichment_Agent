"""Canonical Sophic Stage 1 output schema."""
CANONICAL_COLUMNS = [
    "Extra Field", "Company Name", "First Name", "Last Name", "Job Title",
    "Email", "Email Status", "Phone Number", "Website", "Industry",
    "Employee Size", "Revenue Size", "Physical Address", "City", "State",
    "Zip Code", "Country", "LinkedIn Link", "Level", "Department",
    "Job Function", "Employee Category", "Revenue Category"
]

SYNONYMS = {
    "Company Name": ["company", "company name", "organization", "organisation", "account", "business name"],
    "First Name": ["first name", "firstname", "given name", "forename"],
    "Last Name": ["last name", "lastname", "surname", "family name"],
    "Job Title": ["job title", "title", "position", "designation", "role"],
    "Email": ["email", "email address", "e-mail", "work email", "business email"],
    "Email Status": ["email status", "email verification", "verification status"],
    "Phone Number": ["phone", "phone number", "telephone", "mobile", "mobile number", "direct dial"],
    "Website": ["website", "company website", "domain", "url", "company url"],
    "Industry": ["industry", "sector", "business sector"],
    "Employee Size": ["employee size", "employees", "employee count", "company size", "headcount"],
    "Revenue Size": ["revenue", "annual revenue", "revenue size", "sales revenue"],
    "Physical Address": ["address", "street address", "physical address", "company address"],
    "City": ["city", "town"],
    "State": ["state", "province", "region"],
    "Zip Code": ["zip", "zip code", "postal code", "postcode"],
    "Country": ["country", "nation"],
    "LinkedIn Link": ["linkedin", "linkedin url", "linkedin link", "company linkedin"],
    "Level": ["level", "seniority", "seniority level"],
    "Department": ["department", "function department"],
    "Job Function": ["job function", "function", "role function"],
    "Employee Category": ["employee category", "employee band", "size category"],
    "Revenue Category": ["revenue category", "revenue band"],
    "Extra Field": ["extra field"]
}
