"""Synthetic search results for the page-reading tests.

Every programme, figure, date and sentence here is invented. The pages copy only the kinds of
problem real pages cause: menus, related posts, broken PDF lines, table rows, old rounds and
articles that look like offers. Some addresses use a reviewed funder's domain, because the agent
treats those sites differently; the pages themselves do not exist and say nothing about that funder.
"""
KENYA = "I run a revenue-generating solar energy business in Kenya. I'm looking for grants or loans, no equity."
NIGERIA = "I run a pre-revenue electric mobility startup in Nigeria. I'm looking for grants or loans, no equity."
MENU = "Home\nAbout us\nWhat we do\nNews\nContact us\n[Apply now](https://example.org/apply)\n\n"
FOOT = "\n\nSubscribe to our newsletter\n© 2026 All rights reserved\n\n## Related posts\n\nAnother fund: applications close on 30 June 2027\n"


def page(title, url, excerpt, raw):
    return {"title": title, "url": url, "content": excerpt, "raw_content": raw, "page_requested": True}


KENYA_OFFICIAL = [
    # A story about customers, with a whole fund's size in passing.
    page("Village sellers bring solar lanterns home - AECF", "https://www.aecfafrica.org/synthetic/village-sellers",
         "The study had support from a Ksh.12.6 billion investment fund that gives loans and grants to farming and clean power businesses in Kenya.",
         MENU + "# Village sellers bring solar lanterns home\n\nShopkeepers in western Kenya now stock lanterns beside soap and sugar. "
         "The study had support from a Ksh.12.6 billion investment fund that gives loans and grants to farming and clean power businesses in Kenya. "
         "Buyers told the team that repairs mattered more to them than brand." + FOOT),
    # An annual report that says "apply" in the past tense.
    page("2019 annual report", "https://eepafrica.org/synthetic/2019-annual-report.pdf",
         "Fresh financing lets SunRiver build more solar farms in Ghana and Kenya. Founders from small towns were encouraged to apply.",
         "SYNTHETIC FUND\n2019 annual report\nFounders from small towns were encouraged to apply and several joined the final group. "
         "Fresh financing lets SunRiver build more solar farms in Ghana and Kenya. The team also visited nine villages to see how the first farms were doing."),
    # A real offer, reserved for young people only in the page text.
    page("SUNRISE GREEN LOAN \u2013 Youth Enterprise Development Fund", "https://www.youthfund.go.ke/synthetic/sunrise-green-loan",
         "It finances projects in renewable energy, recycling, beekeeping and tree planting. Loan amount from KSh 15,000.",
         MENU + "# SUNRISE GREEN LOAN\n\nMarch 4, 2025\n\nThe loan targets youth entrepreneurs with green ideas, both new and older "
         "firms. It finances projects in renewable energy, recycling, beekeeping and tree planting.\n\n"
         "The loan amount is between KSh 15,000 and KSh 1,500,000, repaid over 3 to 18 months." + FOOT),
]
KENYA_OPEN = [
    # News of a finished deal.
    page("Kenya: Home solar funding \u2014 Daily Power News", "https://powernews.example/kenya-home-solar-funding",
         "Home solar companies in Kenya secured funding of $14m.",
         "Daily Power News\nKenya: Home solar funding\nHome solar companies in Kenya secured funding of $14m from three banks. "
         "The deal closed on 9 May 2021 and follows a smaller round two years before. The companies will open new shops in five towns and train local repair staff." + FOOT),
    # A listing of a grant already given to someone else.
    page("Stronger Lending for Solar Shops in East Africa (2026)", "https://grantlist.example/grants/stronger-lending-for-solar-shops",
         "Stronger Lending for Solar Shops in East Africa, Harbour Foundation through Lakeside Enterprise Center.",
         "Stronger Lending for Solar Shops in East Africa\nFunder: Harbour Foundation through Lakeside Enterprise Center\n"
         "This grant paid the center to help local solar shops in Kenya, Tanzania and Uganda borrow from banks. "
         "Grant amount: $180,000. Shop owners get support from its trainers." + FOOT),
]
NIGERIA_OFFICIAL = [
    # A closed call in broken PDF text, with a later date that is not the deadline.
    page("NIGERIA CLEAN TRANSPORT CHALLENGE FUND (CTCF) PROGRAMME PROGRAMME BRIEF", "https://www.aecfafrica.org/synthetic/CTCF-Competition-FAQs.pdf",
         "SMEs based in Nigeria can win grants from the programme for practical clean energy and energy saving ideas.",
         "NIGERIA CLEAN TRANSPORT CHALLENGE FUND (CTCF) PROGRAMME\nPROGRAMME BRIEF\nThe CTCF is a EUR 25 million programme funded by donors.\n"
         "**3.** **Who is eligible?**\nPrivate companies that are:\n|  \u2022  | Registered and based in Nigeria.\n"
         "|  \u2022  | In operation for at least two (2) complete accounting\nyears, and able to share audited accounts.\n"
         "**9.** **What size are the awards?**\nGrants range from EUR 90,000 to EUR 700,000 for each company.\n"
         "**14.** **When is the last day to apply?**\nThe call will open at **9:00 am WAT on (Nov 5^th, 2025) 2025 and close on January\n9^th, 2026**. "
         "Late\nentries will be turned away.\n**31.** **What happens after an award?**\nReports are due by 30 April 2027."),
    # A winners' announcement.
    page("PREO announces winners of spring call as applications from Africa reach a new record - PREO", "https://www.preo.org/synthetic/spring-call-winners",
         "Kite Riders will test shared batteries for delivery bikes. Individual grants ranging from \u20ac80,000 up to almost \u20ac250,000 will support the teams as they grow.",
         MENU + "# PREO announces winners of spring call\n\n2 June 2025\n\nThe programme will award \u20ac3.15 million in grants to 18 companies in "
         "clean technology from sub-Saharan Africa. Individual grants ranging from \u20ac80,000 up to almost \u20ac250,000 will support the teams as they grow. "
         "Kite Riders will test shared batteries for delivery bikes. In Nigeria, Palm Pumps will install solar pumps. "
         "Awards also went to electric mobility for buses and ferries." + FOOT),
]
NIGERIA_OPEN = [
    # A repost of a programme run elsewhere.
    page("BLOOM Green Transport E-Mobility Programme - Fresh Jobs Nigeria", "https://freshjobs.example/bloom-green-transport-e-mobility-programme",
         "The BLOOM Green Transport E-Mobility Programme gives grants to electric mobility founders in Nigeria. Applicants can go to the "
         "BLOOM portal to check if they are eligible and start an application.",
         MENU + "# BLOOM Green Transport E-Mobility Programme\n\nThe BLOOM Green Transport E-Mobility Programme gives grants to electric mobility founders "
         "in Nigeria. The programme is open to women founders and women-led groups. Applicants can go to the BLOOM portal to check if they "
         "are eligible and start an application." + FOOT),
    # General lists of loans.
    page("Business Loans for New Nigerian Startups Before First Sales 2025/2026 - Loanscholar", "https://loanscholar.example/2025/07/business-loans-for-startups-with-no-revenue-in-nigeria",
         "Business loans for new startups in Nigeria before first sales. Type: Interest-free loan + grant Amount: Up to $4,000 Eligibility: African entrepreneurs with a workable idea.",
         "Business Loans for New Nigerian Startups Before First Sales\nThe programme offers loans to young startups in Nigeria. Type: Interest-free loan + grant\n"
         "Amount: Up to $4,000\nEligibility: African entrepreneurs with a workable business idea can apply for a loan here." + FOOT),
    page("SME Loans and Grants Nigeria 2026: A Complete Funding Guide for Shop Owners", "https://smstools.example/blog/sme-grants-loans-nigeria-2026-guide",
         "SME loans and grants in Nigeria 2026. The fund offers loans and grants to small firms.",
         "SME Loans and Grants Nigeria 2026\nThe fund offers loans and grants to small firms in Nigeria under four schemes. Apply as soon as you can." + FOOT),
]


# Menus, table rows, other programmes' dates, and a closing date cut in two by the PDF layout.
KENYA_LIVE_2_OFFICIAL = [
    page("BRIGHT Kenya MBG Termsheet", "https://www.aecfafrica.org/synthetic/uploads/2025/09/BRIGHT-Kenya-MBG-Termsheet.pdf",
         "Renewable energy companies are eligible for milestone-based grants in Kenya, including sellers of solar products.",
         "180,000 COMPETITION TERM SHEET FOR CLEAN POWER AND FARM TOOLS (BRIGHT) KENYA PROGRAMME \u2013 MILESTONE-BASED GRANTS This paper sets out "
         "draft terms between the fund and the applicant for grants in Kenya\n2 Length of the programme\n5 years (from Q2 "
         "2025 to Q1 2030)\n\u2022 In operation for at least two years and able to show audited accounts for both\n"
         "2 1 3 2 1 4 2 3 1 4 3 Length in years Length in Years Payment Currency Firm Size (Turnover, USD) Business \u2013 Stage of Growth Funding Range (USD) "
         "80,000 180,000\n3 7 Money from applicants (Matching Funds) The fund requires a financial contribution from each company as a sign of "
         "commitment\n14 Application process " + "The applicant sends a short proposal through the portal and reviewers score it against the list " * 8 +
         "The window closes at 11:59 pm EAT on 12 September 2025.\n16 Disclaimer\nNo costs of any kind will be refunded.\n5\n12 Sept\n2025\n11:59PM EAT"),
    page("LUMA Solar\u2019s New Funding: A Milestone for Home Energy Firms \u2014 Mobile for Development", "https://www.gsma.com/synthetic/luma-solars-new-funding",
         "LUMA Solar announced that it closed its latest funding round, raising US$ 15 million to reach more customers in Kenya, growing from "
         "30,000 homes to 600,000 homes by 2018. The programme provides grants to companies.",
         "LUMA Solar announced that it closed its latest funding round, raising US$ 15 million to reach more customers in Kenya, growing from "
         "30,000 homes to 600,000 homes by 2018. Apply for grants from our ideas fund."),
]
KENYA_LIVE_2_OPEN = [
    KENYA_OPEN[0],
    page("Solar Financing in Kenya: Green Loans from Equity, Jamii, Umoja, & Coastal Bank", "https://installer.example/solar-financing-kenya",
         "Four banks in Kenya offer green loans to SMEs adopting solar.",
         "This guide covers how solar financing works in Kenya, which green loans exist, what banks ask for, and when borrowing makes "
         "sense for your roof. The programme offers loans to businesses in Kenya. Local branches serve many small and medium-sized enterprises."),
    page("Kenya Solar Lamps Program (2026) \u2014 Grant Lister", "https://grantlist.example/grants/kenya-solar-lamps-program",
         "Kenya Solar Lamps Program. World Bank Investment Project Financing project: Kenya Solar Lamps Program. Grant for solar in Kenya. Applications are closed.",
         "World Bank Investment Project Financing project: Kenya Solar Lamps Program.\nThe listing says eligibility covers one country: Republic of Kenya.\n"
         "Riverside Bank's Good Streets 2026 application closes July 1.\nThe Frozen Goods Grants for Food Banks Program closes October 1, 2026, funding "
         "freezers at up to $150,000 per project."),
]
NIGERIA_LIVE_2_OFFICIAL = [
    page("CTCF WINDOW 2.4 TERM SHEET", "https://www.aecfafrica.org/synthetic/uploads/2026/11/Term-sheet_CTCF-Window-2.4.pdf",
         "The window provides grants in Nigeria for renewable energy training. 70% electric vehicles by 2055.",
         "Nigeria\u2019s Clean Transport Plan (CTP) hopes to reach net-zero emissions by 2055, with 190 GW of new power, 70% electric "
         "vehicles, CLEAN TRANSPORT and clean cooking. The change is both an environmental CHALLENGE FUND duty and a chance to "
         "create over 610,000 jobs and USD 7 billion a year. The window supports public and private TVET institutions with grants. Each school taking part "
         "must set goals for training more women and youth. Applicants are required to share a price list showing "
         "their usual tuition fees."),
    page("National Market Trader Grant Scheme (MTGS) Opens To Support Nano Businesses Across Nigeria - Bank of Industry", "https://www.boi.ng/synthetic/market-trader-grant-scheme",
         "The Market Trader Grant Scheme provides a grant of \u20a640,000 to nano businesses across Nigeria.",
         "Open Portal Who We Are Our Story Our People Management Team Our Chart Our Branches Sustainability Sustainability Climate Window Community Projects "
         "Company Strategy Focus Areas Our Subsidiaries \u20a62 Billion Products\nThe Market Trader Grant Scheme provides a grant of \u20a640,000 to nano businesses across "
         "Nigeria. Eligible applicants must show proof that they live in the area where they trade."),
]
NIGERIA_LIVE_2_OPEN = [
    NIGERIA_OPEN[1],
    page("BLOOM Green Transport E-Mobility Programme - Fresh Jobs Nigeria", "https://freshjobs.example/bloom-green-transport-e-mobility-programme",
         "This programme offers monthly, lease-to-own access to clean electric mobility vehicles so drivers can earn an income and learn repairs in Nigeria. "
         "Drivers do not receive a grant to own the vehicle.",
         "This programme offers monthly, lease-to-own access to clean electric mobility vehicles so drivers can earn an income. Drivers can expect to make \u20a630,000 to "
         "\u20a645,000 in weekly revenue by carrying passengers. Target Beneficiaries: Youths, Women, and People Living with Disabilities."),
    page("Grants Corner \u2014 Chance Plaza", "https://chanceplaza.example/grantscorner?tag=62",
         "The Move Electric Campaign is offering $1.2 million in funding for electric mobility in Nigeria.",
         "The Move Electric Campaign is offering $1.2 million in funding through its HOP Fund. The programme supports women founders in Nigeria with grants."),
]


# Development bank project papers, lenders elsewhere, market guides and real investor pages.
SENEGAL = "I run a growth-stage logistics company in Senegal. I need working capital."
RWANDA = "I'm raising equity for a pre-revenue fintech startup in Rwanda."
SENEGAL_OFFICIAL = [
    page("Small Supplier Linkage Program", "https://www.afdb.org/synthetic/projects-and-operations/senegal_-_small_supplier_linkage_program_-_technical_assistance_request.pdf",
         "Processing Stage: Review Committee Project ID: P-XX-000-001 Country: Republic of Senegal Grant Recipient: Baobab Trade Senegal Executing Agency: Baobab Trade. Grant for SMEs.",
         "Processing Stage: Review Committee Project ID: P-XX-000-001 Country: Republic of Senegal Grant Recipient: Baobab Trade Senegal Executing Agency: Baobab Trade. "
         "Training for 90 SMEs so that they can sell to large firms. Financing for companies in Senegal in 2025."),
]
SENEGAL_OPEN = [
    page("How To Finance Trucks And Transport Projects In Senegal \u2014 Sahel Advisers", "https://saheladvisers.example/how-to-finance-transport-projects-in-senegal",
         "How to finance trucks and transport projects in Senegal. Companies secured financing from banks.",
         "How to finance trucks and transport projects in Senegal. Financing a logistics company in Senegal takes patience, and companies secured financing from several banks last year."),
    page("Maple Street Funding", "https://maplestreetfunding.example/",
         "We work with small and mid-sized businesses in shops, kitchens, logistics, clinics and building, companies that need working capital or growth loans.",
         "We offer business loans to small and mid-sized businesses in shops, kitchens, logistics and clinics, companies that need working capital. "
         "Most programs require at least eight months in business, steady monthly sales, and papers such as tax records and bank letters."),
]
RWANDA_OFFICIAL = [
    page("RWANDA - Lakes Innovation Fund \u2014 AfDB", "https://www.afdb.org/synthetic/Projects%20%26%20Operations%20%281166%29%2C%20Project%20Appraisal%20Reports%20%281183%29",
         "The Lakes Innovation Fund (LIF), to be established under the proposed project, will help tech companies that cannot find capital. Equity for companies in Rwanda.",
         "The Lakes Innovation Fund (LIF), to be established under the proposed project, will help tech companies that cannot find capital at different stages in Rwanda "
         "and nearby countries. The fund provides equity to companies. A small office in Kigali would run the project for its first six years."),
    page("Frequently Asked Questions \u2014 Baobab Network", "https://thebaobabnetwork.com/?p=synthetic",
         "We take 9.5% equity in each startup in return for hands-on support in our acceleration programme and an investment of $80,000.",
         "Are non-profit groups eligible to join?\nWe invest in startups across Africa. We take 9.5% equity in each startup in return for hands-on support "
         "in our acceleration programme and an investment of $80,000. We accept applications on a rolling basis, with interviews each month."),
    page("Faqs", "https://www.madica.vc/synthetic/faqs", "Madica is a guided investment program for pre-seed-stage companies in Africa. Apply to the program.",
         "Madica is a guided investment program for pre-seed-stage companies in Africa. Startups must have an early product and ideally a few paying customers, "
         "have raised little outside funding, be operating in an African country, and be led by founders who work on it full time. The program lasts 15 months and each company gets an investment of up to $150,000. Applications are open all year."),
]
RWANDA_OPEN = [
    page("Rwanda Fintech Funding 2026: Key Deals, Investor List, and What Comes Next - Tech Notebook", "https://technotebook.example/blog/rwanda-fintech-funding-2026-key-deals-investor-list",
         "Fintech companies in Rwanda raised funding in 2026. Investors backed several fintech startups.",
         "Fintech companies in Rwanda raised funding in 2026. Investors backed several fintech startups. One fund provides equity to startups, and more deals may follow next year."),
    page("Rwanda Startup Investment Ecosystem 2026", "https://marketbridge.example/blog/rwanda-startup-investment-ecosystem",
         "Rwanda Startup Investment Ecosystem 2026: Angels, Funds and Seed Money Complete Guide. Startups received funding.",
         "Rwanda Startup Investment Ecosystem 2026: Angels, Funds and Seed Money Complete Guide. Startups received funding from a dozen investors active in Rwanda, and the guide names them."),
]


# Investor blogs, a guidance note, an old call reposted, and a term sheet whose only clue is its date.
KENYA_MIX = "I run a revenue-generating solar energy business in Kenya. I'm open to a mix of equity, debt and grants."
RWANDA_4 = [
    page("Getting funded: Kinds of investors for young startups (part 1) \u2014 Baobab Network", "https://thebaobabnetwork.com/synthetic/getting-funded-kinds-of-investors-part-1",
         "Getting funded: Kinds of investors for young startups. Equity investors across Africa back new teams. Apply.",
         "Getting funded: Kinds of investors for young startups. We invest in startups in Africa. First work out what your customers will pay for. Grants, loans, prizes and equity can all help at different times, so compare them before you decide."),
    page("Madica", "https://www.madica.vc/synthetic/blog/two-new-startups-join",
         "Madica is an investment program for startups in Africa, open to any sector. Meadow Ventures is a $620M global early-stage venture firm.",
         "Started in 2022 with Meadow Ventures, Madica is an investment program for startups in Africa, open to any sector. Meadow Ventures is a $620M global early-stage venture firm that backs entrepreneurs. Both new startups will meet their mentors in March."),
]
KENYA_4_OFFICIAL = [
    page("BRIGHT Kenya MBG Termsheet", "https://www.aecfafrica.org/synthetic/uploads/2025/09/BRIGHT-Kenya-MBG-Termsheet.pdf",
         "Solar companies in Kenya are eligible for milestone-based grants after two years in operation.",
         "Grants for solar companies in Kenya. Length 5 years (from Q2 2025 to Q1 2030). In operation for at least two years. Send the finished form and any questions through "
         "the portal The window closes at 11:59 pm EAT on 12 September 2025."),
]
KENYA_4_OPEN = [
    page("Kenya: Home solar funding \u2014 Daily Power News", "https://powernews.example/kenya-home-solar-funding",
         "The government is extending financing to chosen home solar companies in Kenya. The fund supports companies.",
         "The government is extending financing to chosen home solar companies in Kenya so that every village has light by 2028. The programme supports companies in nine counties across the country, starting with the driest ones."),
    page("Lantern-Nuru Home Energy Challenge for Kenyans - fundsforNGOs", "https://listing.example/cat/lantern-nuru-home-energy-challenge-for-kenyans",
         "The programme offers grants and loans to home solar operators in Kenya. Deadline: 6 December 2019",
         "The programme offers grants and loans to home solar operators in Kenya. Deadline: 6 December 2019. Eligible Kenyan home solar operators are asked to send proposals, and three or four awards are likely in this first year of the challenge."),
]
SENEGAL_4_OFFICIAL = [
    page("TERANGA STEP - IETP", "https://www.ietp.com/synthetic/acceleration/teranga-step",
         "The programme supports companies in Senegal, Togo, Cameroon [...] Apply for a loan of \u20ac18,000 per company over 12 months.",
         "The programme is open to very small firms in Senegal, Togo and Cameroon. Loan of \u20ac18,000 per company over 12 months. Companies apply at a partner office in their own city, where advisers offer finance and support."),
    page("PREO Grant Application Guidance Note_Dec24", "https://www.preo.org/synthetic/uploads/2024/12/grant-application-guidance-note-dec2024.pdf",
         "The fund gives grants to firms in sub-Saharan Africa. Who can apply.", "The fund gives grants to firms in sub-Saharan Africa. " * 6),
    page("Overview of new ways to help small firms \u2014 PROPARCO", "https://www.proparco.fr/synthetic/article/overview-new-ways-help-small-firms",
         "Some banks avoid loans to small African businesses. Guarantees help. Eligible companies in Senegal.", "Some banks avoid loans to small African businesses in Senegal. Guarantees help companies that apply. " * 3),
]
SENEGAL_4_OPEN = [
    page("Logistics Funding & Grants in Senegal (2026)", "https://startupdirectory.example/funding/logistics/senegal", "Grants for logistics firms in Senegal. The fund offers grants to logistics companies.",
         "Grants for logistics firms in Senegal. The fund offers grants to logistics companies in Senegal, and this page links to other programmes too. " * 2),
    page("SOLEIL SME Support Senegal", "https://grantguide.example/grant/senegal-soleil-sme-support",
         "SOLEIL offers loans of $4,000-$90,000 to small firms in Senegal. The programme offers loans to SMEs.",
         "The programme offers loans of $4,000-$90,000 to SMEs in Senegal. You must register the business in Senegal first; check that your papers are complete before the 30 Oct 2026 deadline. "
         "Rocket Accelerator (Global) is another option."),
]
