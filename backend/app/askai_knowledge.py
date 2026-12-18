"""Ask AI knowledge base for EquityLens.

Static, zero-credit English explanations of investing concepts and of every
EquityLens screen. Pure concept / screen-guide questions are answered from
here first — no AI key, no credits, works in demo mode. Live or
stock-specific questions never come here (askai.py guards that): this module
only explains what things mean, it never says buy or sell.
"""
from __future__ import annotations

import re


def _e(id, title, aliases, simple, example, watch, route="", label="", level="Basics"):
    return {"id": id, "title": title, "aliases": aliases, "simple": simple, "example": example,
            "watch_outs": watch, "route": route, "route_label": label, "level": level}


# id, title, aliases, simple explanation, worked example, watch-outs, EquityLens page
ENTRIES = [
    _e("share", "What is a share (stock)?", ["what is a share", "what is a stock", "share meaning", "equity share"],
       "A share is a small piece of ownership in a company. If the company grows its profits over years, each piece usually becomes more valuable; if it struggles, the piece loses value. Shareholders are last in line if a company fails — lenders are paid first.",
       "A company with 1 crore shares at ₹500 is valued by the market at ₹500 crore (its market cap). Owning 100 shares = owning 100/1,00,00,000 of the business.",
       ["Price moves daily with mood; business value changes slowly. Judge the business, not the daily tick.",
        "A low share price does not mean cheap — what matters is price vs earnings and value."],
       "rankings", "Top Picks"),
    _e("market-cap", "Market cap and company size", ["market cap", "market capitalisation", "market capitalization", "large cap", "mid cap", "small cap"],
       "Market cap = share price × total shares. It is the market's price tag for the whole company. Large caps are big, usually steadier companies; small caps are smaller, can grow faster and also fall harder and be harder to exit.",
       "Price ₹200 × 50 crore shares = ₹10,000 crore market cap.",
       ["Compare market cap with profit (that is roughly the P/E idea), not with the share price alone.",
        "Small caps can have thin trading — big orders move the price."],
       "screener", "Screener"),
    _e("pe", "P/E ratio", ["p/e", "pe ratio", "price to earnings", "price earnings ratio", "what is pe"],
       "P/E = share price ÷ earnings per share (EPS). It says how many rupees you pay for ₹1 of yearly profit. Lower is cheaper for the same profit, but a low P/E can also mean the market expects profit to fall.",
       "Price ₹600, EPS ₹30 → P/E 20. You pay ₹20 for every ₹1 of annual profit; earnings yield is the reverse, 5%.",
       ["Compare P/E with the company's own history and with similar companies, not with the whole market.",
        "One bad or one-off year distorts EPS and therefore P/E. EquityLens shows P/E vs its 10-year median."],
       "rankings", "Top Picks"),
    _e("peg", "PEG ratio (P/E vs growth)", ["peg", "peg ratio", "p/e vs peg", "pe vs peg"],
       "PEG = P/E ÷ expected profit growth %. It adjusts P/E for growth: a fast grower can deserve a higher P/E. Around 1 is often called fair, below 1 cheap for its growth, well above 1 demanding — but only if the growth actually arrives.",
       "P/E 30 with 20% profit growth → PEG 1.5. P/E 15 with 20% growth → PEG 0.75.",
       ["PEG is only as good as the growth estimate inside it. Past growth is not a promise.",
        "Useless when profits are falling or negative."],
       "screener", "Screener"),
    _e("pb", "P/B ratio (price to book)", ["p/b", "pb ratio", "price to book", "book value"],
       "Book value is what would be left for shareholders if assets were sold and debts paid, per the balance sheet. P/B = price ÷ book value per share. It matters most for banks and finance companies, whose assets are mostly money-like.",
       "Book value ₹250/share, price ₹500 → P/B 2. You pay double the accounting net worth.",
       ["For asset-light businesses (IT, brands) book value misses the real assets, so P/B looks high and means little.",
        "A low P/B with poor returns on equity can be a trap, not a bargain."],
       "screener", "Screener"),
    _e("ev-ebitda", "EV/EBITDA", ["ev/ebitda", "ev ebitda", "enterprise value"],
       "Enterprise value (EV) = market cap + debt − cash: roughly what buying the whole business, debt included, would cost. EV/EBITDA compares that with operating profit before interest, tax and depreciation. It lets you compare companies with different debt levels fairly.",
       "Market cap ₹1,000 cr + debt ₹300 cr − cash ₹100 cr = EV ₹1,200 cr. EBITDA ₹150 cr → EV/EBITDA 8.",
       ["EBITDA ignores the cost of replacing machines (capex) — check cash flow too.",
        "Leases and other obligations can hide outside 'debt'."],
       "screener", "Screener", "Advanced"),
    _e("dcf", "DCF and fair value", ["dcf", "discounted cash flow", "fair value", "how is fair value", "valuation lab"],
       "A discounted cash flow (DCF) estimate asks: what are all the future cash flows of this business worth today? Future rupees are worth less than today's, so they are 'discounted'. EquityLens's Valuation Lab blends methods like this into a fair-value range (low–mid–high), not a single magic number.",
       "If fair value mid is ₹1,400 and price is ₹1,100, upside to mid is about +27% — if the assumptions hold.",
       ["Small changes in growth or discount rate move fair value a lot. Treat it as a range with assumptions, not truth.",
        "Fair value says nothing about when price will move towards it."],
       "rankings", "Top Picks", "Advanced"),
    _e("margin-of-safety", "Margin of safety", ["margin of safety", "upside to fair value"],
       "Margin of safety is the gap between price and estimated fair value. Buying well below fair value leaves room for your estimates to be wrong. The bigger and more uncertain the business, the bigger the gap a careful investor wants.",
       "Fair value ₹1,000, price ₹700 → 30% margin of safety. Even if fair value is really ₹850, you are still below it.",
       ["A big gap can also mean the market knows something the model does not — check red flags first.",
        "Margin of safety protects against error; it does not guarantee returns."],
       "rankings", "Top Picks"),
    _e("roe", "ROE (return on equity)", ["roe", "return on equity"],
       "ROE = profit ÷ shareholders' money (equity). It shows how well the company uses owners' capital. Consistently high ROE (say 15%+) usually signals a good business — unless it is manufactured with heavy debt.",
       "Profit ₹180 cr on equity ₹1,000 cr → ROE 18%.",
       ["Debt inflates ROE: borrow a lot and equity stays small. Check debt and ROCE alongside.",
        "One year can mislead; EquityLens averages 5 years."],
       "screener", "Screener"),
    _e("roce", "ROCE / ROIC (return on capital)", ["roce", "roic", "return on capital", "good roce", "what is a good roce"],
       "ROCE = operating profit ÷ all capital used (equity + debt). ROIC is the same idea after tax. It answers: for every ₹100 locked into the business, how many rupees of operating profit come out each year? Above the cost of borrowing (roughly 10–12% in India) the business creates value; well above it, it compounds.",
       "Operating profit ₹200 cr on capital ₹1,000 cr → ROCE 20%. At 20% for years, profits can double roughly every 3–4 years if reinvested at the same rate.",
       ["Compare ROCE with the company's borrowing cost and with peers in the same industry.",
        "Old, fully-depreciated assets can flatter ROCE; new capex can depress it temporarily."],
       "screener", "Screener"),
    _e("piotroski", "Piotroski F-score", ["piotroski", "f-score", "f score"],
       "The Piotroski F-score is 9 yes/no checks on profitability, leverage/liquidity and operating efficiency, each worth 1 point. 8–9 means fundamentals improved across the board last year; 0–2 means they weakened. It measures direction of financial health, not cheapness.",
       "A company scoring 9/9 improved profit, cash flow, margins and asset use while reducing debt — a clean sweep.",
       ["It looks at one year's change, so a great company can score mid-range in a flat year.",
        "Always read which checks failed — EquityLens lists them on the Forensics tab."],
       "guide", "Guide", "Advanced"),
    _e("altman", "Altman Z-score", ["altman", "z-score", "z score"],
       "The Altman Z-score combines working capital, retained earnings, operating profit, market value vs debt, and sales vs assets into one bankruptcy-risk gauge. Above ~3 is the safe zone, 1.8–3 is grey, below 1.8 is distress territory (exact bands vary by version).",
       "Z of 4+ usually means the balance sheet can absorb a bad year; Z under 1.8 deserves deep caution.",
       ["Built for manufacturers; for banks/finance companies EquityLens may mark it not applicable.",
        "It is a warning light, not a prediction with a date."],
       "guide", "Guide", "Advanced"),
    _e("beneish", "Beneish M-score", ["beneish", "m-score", "m score", "earnings manipulation"],
       "The Beneish M-score looks for fingerprints of earnings manipulation: receivables growing faster than sales, margins shrinking while profits rise, heavy accruals, and similar patterns. Above about −1.78 the model flags 'likely manipulator'; below it, manipulation is unlikely.",
       "M of −2.4 = unlikely to be manipulating. M of −1.2 = read the annual report very carefully.",
       ["Fast-growing honest companies can trip the model — a flag means investigate, not accuse.",
        "It cannot detect every fraud; cash-flow checks matter too."],
       "guide", "Guide", "Advanced"),
    _e("forensics", "Forensic scores in EquityLens", ["forensic", "forensics", "accounting quality"],
       "EquityLens's Forensics tab runs three independent accounting-health models — Piotroski (improving or weakening), Altman (bankruptcy risk) and Beneish (manipulation fingerprints) — plus DuPont (where ROE comes from). Together they ask: are the reported profits believable and is the balance sheet safe?",
       "Strong pattern: Piotroski 8–9, Altman safe zone, Beneish unlikely. Any one flashing red means read that section before trusting the valuation.",
       ["Forensics check the past year's statements; they cannot see next quarter.",
        "Banks and NBFCs need different checks — some scores show 'not available' for them."],
       "guide", "Guide", "Advanced"),
    _e("dupont", "DuPont analysis", ["dupont", "du pont"],
       "DuPont breaks ROE into three parts: net margin × asset turnover × leverage (assets/equity). It shows whether high ROE comes from real profitability and efficiency, or just from borrowing a lot.",
       "Margin 10% × turnover 1.2 × leverage 1.5 = ROE 18%. Same 18% from margin 5% × turnover 1 × leverage 3.6 is far riskier.",
       ["Rising leverage as the main ROE driver is a warning sign.",
        "Compare DuPont parts with peers, not across industries."],
       "guide", "Guide", "Advanced"),
    _e("cagr", "CAGR (compound annual growth rate)", ["cagr", "compound annual growth"],
       "CAGR is the smooth yearly growth rate that takes you from start to end value. It removes year-to-year noise so different periods can be compared. Sales CAGR and profit CAGR over 5 years are EquityLens's standard growth yardsticks.",
       "Profit ₹100 cr → ₹161 cr in 5 years is 10% CAGR (100 × 1.1^5 ≈ 161), even if individual years jumped around.",
       ["CAGR hides the path — check whether growth was steady or one big year.",
        "A low starting base makes CAGR look spectacular."],
       "screener", "Screener"),
    _e("drawdown", "Drawdown", ["drawdown", "max drawdown", "biggest fall"],
       "Drawdown is the fall from a peak to the lowest point after it, before recovery. Max drawdown is the worst such fall in the period. It tells you the pain you would have had to sit through, which return alone never shows.",
       "Peak ₹1,200 → trough ₹840 = −30% drawdown. Getting back to ₹1,200 then needs +43%, not +30%.",
       ["Recovering from −50% needs +100%. Deep drawdowns are mathematically brutal.",
        "Ask EquityLens 'biggest drawdown in the last 3 years' for any stock or index."],
       "dashboard", "Dashboard"),
    _e("cash-flow", "Cash flow vs profit (CFO/PAT)", ["cash flow", "cfo", "operating cash flow", "profit vs cash"],
       "Profit is an opinion (accounting choices); cash is a fact. Operating cash flow (CFO) is cash actually generated by the business. CFO/PAT near or above 1 over several years means reported profits turn into cash. Persistently below ~0.7 means profits are stuck in receivables or inventory.",
       "PAT ₹100 cr and CFO ₹105 cr over 5 years → CFO/PAT 1.05, profits are real cash.",
       ["One year can swing with working capital; judge 5 years together, as EquityLens does.",
        "Free cash flow = CFO − capex: what is left for owners after maintaining the business."],
       "screener", "Screener"),
    _e("debt", "Debt, D/E and interest coverage", ["debt to equity", "d/e", "interest coverage", "how much debt", "debt ratio"],
       "Debt-to-equity (D/E) compares borrowings with owners' money. Interest coverage = operating profit ÷ interest: how many times over the company can pay its interest bill. Low D/E (under ~0.5 for most non-finance companies) and coverage above ~4–5× usually mean a safe balance sheet.",
       "D/E 0.05 = almost debt-free. Coverage 100× = interest is a rounding error. Coverage under 2× = one bad year hurts.",
       ["Banks and NBFCs run on borrowed money by design — D/E means something different there.",
        "Watch debt trend and pledging, not just today's level."],
       "screener", "Screener"),
    _e("dividend", "Dividends and dividend yield", ["dividend", "dividend yield"],
       "A dividend is cash a company pays shareholders from profits. Dividend yield = yearly dividend ÷ price. High yield can mean generous payouts — or a price that fell because the dividend is about to be cut.",
       "Dividend ₹16/share at price ₹1,000 → 1.6% yield, plus whatever the price does.",
       ["Check payout ratio (dividend ÷ profit): paying out more than profit is unsustainable.",
        "Dividends are taxed in your hands in India; growth companies may serve you better by reinvesting."],
       "screener", "Screener"),
    _e("split-bonus", "Stock split and bonus shares", ["stock split", "bonus shares", "bonus issue", "split"],
       "A split cuts each share into smaller pieces (1 share of ₹10 face value becomes 5 of ₹2); a bonus issues free extra shares from reserves (1:1 doubles your count). In both, price adjusts down in proportion and your total holding value is unchanged at that moment. They improve liquidity, not wealth.",
       "100 shares at ₹1,000, 1:1 bonus → 200 shares at ~₹500. Same ₹1,00,000.",
       ["A one-day price 'crash' of ~50% or ~80% in old charts is usually a split/bonus adjustment, not a real fall — Ask AI flags this.",
        "Bonus/split announcements are not by themselves a reason to buy."],
       "guide", "Guide"),
    _e("fii-dii", "FII and DII flows", ["fii", "dii", "fpi", "foreign investors", "institutional flows", "fii flows"],
       "FIIs/FPIs are foreign institutional investors; DIIs are domestic ones (mutual funds, insurers, pension funds). Their daily net buying/selling is published after market hours. Persistent FII selling with DII buying has been India's recent pattern — domestic SIP money absorbing foreign exits.",
       "FII −₹2,000 cr and DII +₹2,500 cr on a day = foreigners sold, domestic funds bought more; index impact was cushioned.",
       ["One day's flow is noise; look at weeks and months (EquityLens FII/DII page).",
        "Flows follow global mood and valuations — they explain moves, they don't predict them reliably."],
       "fiidii", "FII / DII"),
    _e("promoter", "Promoter holding and pledging", ["promoter holding", "promoter pledge", "pledged shares", "shareholding pattern"],
       "Promoters are the founding/controlling shareholders. Rising promoter holding often signals confidence; falling holding or rising pledged shares (promoter borrowing against their shares) is a classic warning — if price falls, lenders can force-sell pledged shares and push price down further.",
       "Promoter 56% and rising, pledge nil = aligned and safe. Pledge above ~20% of promoter holding = investigate hard.",
       ["Check FII/DII trend in the same shareholding table — who is buying from whom matters.",
        "US companies have no promoter concept; EquityLens does not score ownership there."],
       "guide", "Guide"),
    _e("mutual-fund", "Mutual funds and NAV", ["mutual fund", "what is nav", "nav", "fund units"],
       "A mutual fund pools money from many investors and a manager invests it per the scheme's mandate. NAV (net asset value) is the per-unit price, declared daily after markets close. You own units, not the underlying shares directly.",
       "₹10,000 invested at NAV ₹50 = 200 units. If NAV rises to ₹55, your holding is ₹11,000 before taxes/exit load.",
       ["NAV level alone says nothing — a ₹20 NAV fund is not 'cheaper' than a ₹200 NAV fund; returns % matter.",
        "Check category, expense ratio, consistency and portfolio overlap before choosing."],
       "funds", "FundLens"),
    _e("sip", "SIP (systematic investment plan)", ["sip", "systematic investment"],
       "A SIP invests a fixed amount every month into a fund, buying more units when NAV is low and fewer when high (rupee-cost averaging). It removes timing decisions and builds the habit; it does not remove market risk.",
       "₹10,000/month for 15 years at 12% yearly return ≈ ₹50 lakh from ₹18 lakh invested — compounding does the heavy lifting late.",
       ["SIP in a poor fund is still a poor fund — review the fund yearly.",
        "Stopping SIPs in falls destroys the averaging benefit exactly when it helps most."],
       "funds", "FundLens"),
    _e("expense-ratio", "Expense ratio (fund/ETF cost)", ["expense ratio", "fund charges", "ter"],
       "The expense ratio is the yearly fee a fund charges, as % of your money, deducted daily from NAV. Index funds/ETFs often charge 0.05–0.3%; active equity funds 0.5–1.5%+ (direct plans cheaper than regular). Costs compound against you exactly like returns compound for you.",
       "1% extra yearly cost on ₹10 lakh growing 20 years can eat roughly ₹4–5 lakh of final value.",
       ["Always prefer direct plans if you invest yourself — same fund, lower fee.",
        "Cheap is not automatically good; but expensive must prove it earns the fee."],
       "funds", "FundLens"),
    _e("etf-index", "Index fund / ETF vs active fund", ["index fund", "etf", "index vs active", "active fund", "passive"],
       "An index fund/ETF simply copies an index (NIFTY 50, S&P 500) at very low cost; an ETF trades on the exchange like a share, an index fund is bought at day-end NAV. An active fund's manager tries to beat the index and charges more. Over long periods most active funds in a category fail to beat their index after fees — the ones that do must be found in advance, which is the hard part.",
       "NIFTY index fund at 0.1% fee vs active large-cap at 1%: the active fund must beat NIFTY by ~0.9%/yr just to tie.",
       ["Check tracking error for index funds/ETFs — how closely they follow the index.",
        "In small/mid-cap categories active managers have historically had more room; check rolling returns, not 1-year ranks."],
       "funds", "FundLens"),
    _e("ipo", "IPO basics", ["ipo", "initial public offering", "ipo listing"],
       "An IPO is a private company selling shares to the public for the first time and listing on an exchange. You apply in a price band; if oversubscribed, allotment is by lottery for retail. Listing-day gains are famous but IPOs are priced by sellers who know the business best — many list below issue price.",
       "Issue price ₹500, lists at ₹650 = +30% listing gain; lists at ₹420 = −16% and you own a falling new stock.",
       ["Read the RHP (EquityLens has an RHP reader): why is money being raised, who is selling, at what valuation vs listed peers?",
        "Grey-market premium is unofficial chatter, not a guarantee."],
       "ipo", "IPO"),
    _e("rhp", "RHP / DRHP (IPO prospectus)", ["rhp", "drhp", "prospectus", "red herring"],
       "The DRHP is the draft offer document filed with SEBI; the RHP is the final version with the price band. It contains the business, financials, risks, objects of the issue (what the money is for) and who is selling. It is long, but the risk factors and financial tables are where IPO truth lives.",
       "If most of the issue is 'offer for sale' by existing owners rather than fresh money into the company, ask why insiders are exiting at this price.",
       ["Check profit trend, cash flow and related-party transactions in the RHP, not just the marketing summary.",
        "EquityLens IPO page summarises RHPs — use it, then verify key numbers."],
       "ipo", "IPO", "Advanced"),
    _e("index", "What is an index (NIFTY, SENSEX, S&P 500)?", ["what is nifty", "what is sensex", "stock index", "index meaning", "s&p 500 meaning"],
       "An index tracks a basket of companies as one number. NIFTY 50 = 50 large NSE companies, SENSEX = 30 BSE companies, S&P 500 = 500 large US companies. Bigger companies carry more weight (free-float market-cap weighted), so a few giants move the index most.",
       "NIFTY up 1% can hide 30 stocks falling, if the heavyweights rose enough. Breadth (advancers vs decliners) shows the inside story — see Dashboard.",
       ["Index level (e.g. 25,000) has no 'cheap/expensive' meaning alone; index P/E does.",
        "Your portfolio beating/lagging the index is the honest scoreboard."],
       "dashboard", "Dashboard"),
    _e("scores", "EquityLens scores and verdict", ["equitylens score", "how does equitylens score", "overall score", "business score", "valuation score", "verdict meaning", "scorecard"],
       "Every stock gets 0–100 scores: Business (growth, quality, financial strength, cash generation, ownership) and Valuation (price vs fair value and history), combined into Overall. The verdict label (e.g. 'High quality, fairly priced') is the plain-English summary of those two axes. High business + high valuation score = good company at a good price; high business + low valuation = good company, demanding price.",
       "Business 84, Valuation 55, Overall 78: strong company, price roughly fair — returns must come from growth, not re-rating.",
       ["Scores summarise data; they are not a buy/sell instruction. Read red flags and forensics too.",
        "Scores change as new results arrive — a stale scan can mislead."],
       "rankings", "Top Picks"),
    _e("entry-decision", "Entry decision (Enter / Wait / Avoid)", ["entry decision", "enter wait avoid", "entry verdict"],
       "The entry decision is EquityLens's fixed, backtested rule set answering 'is now a reasonable time to start researching an entry, for a 1–3 year holding?' It checks business quality, value vs history, trend/timing and nearby events (results). The AI can explain it but cannot change it, and its track record vs peers is shown with the call.",
       "'Enter now' with value state 'Full' means trend and business pass, but price is full vs fair value — shown for information, so you know returns need growth.",
       ["It is a research-timing rule, not personalised advice or a guarantee; history is not a promise.",
        "'Wait' usually names what would change it — use that as your watch condition."],
       "guide", "Guide", "Advanced"),
    _e("price-map", "Price map: support, resistance, zones", ["price map", "support and resistance", "support level", "resistance level"],
       "The Price map shows where a stock has repeatedly stopped falling (support zones) or stopped rising (resistance zones), measured from its own daily prices, plus how far it is from its 52-week high and what similar falls did next. Zones are areas (lo–hi), not exact lines, and EquityLens checks whether real zones beat random prices before calling them reliable.",
       "Support zone ₹1,380–1,410 held 4 of 5 tests: buyers appeared there before. It can still break — a zone is a map, not a floor.",
       ["A level tested many times can weaken, not strengthen — each test consumes buyers.",
        "Never size a decision on a zone alone; combine with business and value."],
       "guide", "Guide", "Advanced"),
    _e("moat", "Moat (competitive advantage)", ["moat", "competitive advantage"],
       "A moat is whatever protects a company's profits from competitors: brand, network effects, switching costs, cost advantage, licences, distribution. Moats show up in numbers as durable high ROCE and margins across cycles.",
       "A payments network everyone already uses (network effect) can raise prices slightly without losing users — that pricing power is the moat in action.",
       ["Moats erode — technology and regulation can drain them. Watch ROCE and market share trend.",
        "'Market leader' is not automatically a moat if customers can switch free."],
       "screener", "Screener"),
    _e("eps", "EPS (earnings per share)", ["eps", "earnings per share"],
       "EPS = net profit ÷ number of shares. It is profit belonging to each share, and the denominator of P/E. EPS growth over years, not one quarter, is what ultimately pulls share prices up.",
       "Profit ₹500 cr, 10 crore shares → EPS ₹50. At price ₹1,000, P/E = 20.",
       ["Buybacks shrink share count and lift EPS even if total profit is flat — check both.",
        "Diluted EPS counts potential shares (ESOPs, convertibles) — the conservative number."],
       "screener", "Screener"),
    _e("margins", "Margins (OPM, net margin)", ["operating margin", "opm", "net margin", "margin meaning"],
       "Operating margin (OPM) = operating profit ÷ sales: how much of each rupee of sales survives core business costs. Net margin is after interest and tax. Expanding margins with growing sales is powerful; shrinking margins while sales grow can mean pricing pressure or rising costs.",
       "Sales ₹1,000 cr, operating profit ₹200 cr → OPM 20%. If OPM falls to 15% on same sales, operating profit drops 25%.",
       ["Compare margins within an industry — 5% is great for retail, poor for software.",
        "One-off income can inflate net margin; OPM is cleaner."],
       "screener", "Screener"),
    _e("working-capital", "Working capital and receivables", ["working capital", "receivables", "inventory days"],
       "Working capital is money stuck in inventory and receivables (customers who haven't paid) minus what you owe suppliers. Growing sales that consume ever more working capital eat cash — profits look fine, bank balance doesn't.",
       "Sales up 20% but receivables up 60% = customers paying slower or sales pushed at quarter-end. CFO/PAT will expose it.",
       ["Receivable days rising for several quarters is a classic early warning.",
        "Negative working capital (suppliers fund you) is a strength in retail/FMCG models."],
       "guide", "Guide", "Advanced"),
    _e("bulk-block", "Bulk and block deals", ["bulk deal", "block deal"],
       "A bulk deal is a large trade (over 0.5% of a company's shares) executed on the exchange and disclosed same day; a block deal is a large negotiated trade in a special window at a fixed price. They show big money entering or exiting, with names attached.",
       "A known fund buying 1% via bulk deal at market price is a stronger signal than anonymous volume.",
       ["One deal can be a portfolio reshuffle, not conviction — look for repeated buying.",
        "Promoter/entity selling via block deal deserves a 'why?' check."],
       "money", "Smart Money"),
    _e("insider", "Insider trading disclosures", ["insider buying", "insider selling", "insider trading"],
       "Directors, promoters and key employees must disclose their trades in their own company's shares. Cluster insider buying near lows is one of the oldest positive signals; selling is weaker evidence (people sell for many personal reasons).",
       "Three directors buying in the same month after a fall ≠ guarantee, but they know the order book better than you do.",
       ["Check size vs their existing holding — token buys can be signalling theatre.",
        "US insider data (Form 4) is in EquityLens Smart Money for US stocks too."],
       "money", "Smart Money"),
    _e("delivery", "Delivery percentage", ["delivery percentage", "delivery volume"],
       "Delivery % = shares actually taken into demat accounts ÷ total traded volume. High delivery % means buyers are taking shares home (investment intent); low delivery % means mostly intraday churn/speculation.",
       "Volume doubles with delivery % rising to 65% = accumulation-like. Volume doubles with delivery 15% = traders passing shares around.",
       ["Compare delivery % with the stock's own average, not an absolute number.",
        "Delivery data is end-of-day; it confirms, it does not predict intraday."],
       "money", "Smart Money"),
    _e("surveillance", "ASM / GSM surveillance", ["asm", "gsm", "surveillance", "trade to trade"],
       "Exchanges put stocks with abnormal price/volume or weak fundamentals under Additional/Graded Surveillance Measures: higher margins, price bands, trade-to-trade settlement (no intraday netting). It is the exchange saying 'this stock is being gamed or is risky — slow down'.",
       "A stock moving into GSM stage 2+ becomes hard to exit quickly — liquidity can vanish.",
       ["Surveillance entry after a sharp run-up is a strong caution flag, whatever the story.",
        "EquityLens flags ASM/GSM in Smart Money and on the stock page."],
       "money", "Smart Money"),
    _e("breadth", "Market breadth (advance/decline)", ["breadth", "advance decline", "advancers decliners"],
       "Breadth counts how many stocks rose vs fell, regardless of index weight. An index up on narrow breadth (few heavyweights up, most stocks down) is fragile; broad participation makes a move healthier.",
       "NIFTY +0.8% but only 18 of 50 stocks up = narrow, heavyweight-led day. Check Dashboard breadth before celebrating.",
       ["Breadth diverging from index for weeks can precede corrections — a warning, not a timer.",
        "Sector breadth (Heatmap) shows where participation is real."],
       "dashboard", "Dashboard"),
    _e("sector-rotation", "Sector rotation", ["sector rotation", "which sector"],
       "Money rotates between sectors as rates, commodity prices and earnings cycles change: banks and cyclicals often lead early recoveries, defensives (FMCG, pharma) hold up in fear, IT follows global tech spending and the rupee. Rotation explains why 'the market' can be flat while your sector soars or sinks.",
       "Crude falls → airlines/paints/oil marketers gain margin; rupee weakens → IT exporters gain. EquityLens Heatmap + rotation shows this daily.",
       ["Chasing last month's hottest sector usually buys the end of the move.",
        "Your portfolio's sector mix is a risk decision — check it in My Portfolio x-ray."],
       "heatmap", "Heatmap"),
    _e("results-season", "Results / earnings season", ["results season", "earnings season", "quarterly results"],
       "Every quarter listed companies publish results (sales, profit, margins) within regulatory deadlines. Prices move less on the absolute numbers and more on surprise vs expectations and on management guidance for coming quarters.",
       "Profit up 15% but guidance cut → stock falls. Profit down 5% but better than feared + strong guidance → stock rises.",
       ["Check the Calendar page for results dates of your stocks; avoid judging a stock the day before results on rumours.",
        "One quarter is weather; 8 quarters is climate. EquityLens shows both."],
       "calendar", "Calendar"),
    _e("guidance", "Management guidance", ["guidance", "management targets"],
       "Guidance is management's own forecast: growth, margins, capex, debt plans. Its value depends on track record — EquityLens's guidance check grades each target against what the company actually delivered historically.",
       "Guiding 15% growth after delivering 8% for 5 years = stretch. Guiding 12% after delivering 13% = believable.",
       ["Watch guidance revisions: quiet cuts in concalls matter more than headline profit.",
        "No guidance is also information — some honest companies refuse to forecast."],
       "guide", "Guide"),
    _e("buyback", "Share buyback", ["buyback", "share repurchase"],
       "In a buyback the company buys its own shares (tender offer at a fixed price, or open market) and extinguishes them. Fewer shares → each remaining share owns more of the profit, lifting EPS. It signals management thinks shares are undervalued — or that it has no better use for cash.",
       "Buyback of 5% of shares at fair price lifts EPS ~5% mechanically.",
       ["Buyback at a very high price destroys value for remaining holders.",
        "Check whether promoters participate — tendering promoters while preaching confidence is a mismatch."],
       "guide", "Guide"),
    _e("compounding", "Compounding and time in market", ["compounding", "power of compounding", "long term investing"],
       "Compounding is returns earning returns. At 12%/yr money doubles about every 6 years; at 15%, every 5. The biggest ingredient is uninterrupted time — which is why avoiding permanent loss and panic-selling matters more than finding one multibagger.",
       "₹1 lakh at 12% for 30 years ≈ ₹30 lakh. The last 10 years add more than the first 20 combined.",
       ["Compounding works on costs and taxes too — keep both low.",
        "It needs the underlying business to keep earning high ROCE; price compounding without profit compounding ends."],
       "guide", "Guide"),
    _e("diversification", "Diversification and position sizing", ["diversification", "position size", "how many stocks"],
       "Diversification spreads risk so one company's disaster cannot ruin you. For most retail portfolios 12–25 stocks across sectors balances knowledge and safety; 50+ stocks you cannot follow is a closet index fund with extra work. Position size should reflect conviction and downside, not excitement.",
       "A 2% position halving costs 1% of portfolio. A 25% position halving costs 12.5% — same stock, different risk.",
       ["Owning 5 banks is not diversification — it is one bet five times.",
        "My Portfolio x-ray shows concentration and sector mix."],
       "portfolio", "My Portfolio"),
    _e("beta-volatility", "Beta and volatility", ["beta", "volatility", "standard deviation"],
       "Volatility is how much a price swings; beta measures swing vs the index (beta 1.3 = tends to move 30% more than NIFTY, both ways). High beta is not high return — it is high drama, which many investors cannot hold through.",
       "Beta 0.7 defensive stock falls ~7% when index falls 10% (roughly, on average).",
       ["Beta is backward-looking and unstable for small caps.",
        "Judge volatility against your holding period: daily swings matter little for a 10-year holder."],
       "dashboard", "Dashboard", "Advanced"),
    _e("reverse-dcf", "Reverse DCF (implied growth)", ["reverse dcf", "implied growth"],
       "A reverse DCF flips valuation: instead of assuming growth to get value, it takes today's price and solves for the growth the market is already assuming. Then you judge one question — is that growth believable vs what the company delivered?",
       "Price implies 16%/yr profit growth for 10 years; company delivered 13% in last 5. You are paying for acceleration — possible, but name it.",
       ["EquityLens shows implied vs delivered growth on the stock page (3·5·10y).",
        "Implied growth above ~20% for a large company is a high bar historically."],
       "guide", "Guide", "Advanced"),
    _e("pe-bands", "P/E bands (valuation vs own history)", ["pe band", "p/e band", "median pe", "cheap vs history"],
       "P/E bands plot price against lines of constant P/E (e.g. 15×, 20×, 25× earnings) over years. They show whether today's multiple is high or low for this company — more honest than comparing with other industries. EquityLens also reports the P/E percentile vs its own history.",
       "P/E 27 vs 10-year median 31.5 = cheaper than its usual self, even if 27 sounds 'high' in isolation.",
       ["A structurally changed business (new segment, demerger) makes old bands less relevant.",
        "Cheap vs history can stay cheap if growth permanently slowed — check why."],
       "guide", "Guide", "Advanced"),
    _e("red-flags", "Red flags in EquityLens", ["red flags", "warning signs", "red flag"],
       "Red flags are automatic warnings from the data: falling promoter holding, pledging, weak cash conversion, rising debt, margin collapse, surveillance status, forensic warnings and similar. One flag is a question; a cluster is a pattern. Severity (high/medium) tells you where to look first.",
       "Pledge rising + CFO/PAT 0.5 + Beneish flag together = stop and investigate before any valuation debate.",
       ["Flags are prompts to read, not verdicts — some have innocent explanations in the annual report.",
        "Absence of flags is not a clean chit; it means these checks passed."],
       "guide", "Guide"),
    _e("fno-basics", "F&O basics (futures & options) — caution", ["futures and options", "f&o", "what are options", "derivatives"],
       "Futures are contracts to buy/sell later at today's agreed price; options give the right (not obligation) to buy (call) or sell (put) at a strike price for a premium. Leverage means small moves create large gains/losses, and options lose value with time. SEBI studies repeatedly show the large majority of retail F&O traders lose money.",
       "Buying a ₹50 premium option that expires worthless = −100% on that trade, however 'right' the direction was a week later.",
       ["EquityLens is a research app for investing; it does not place F&O trades.",
        "Never trade F&O with money you cannot afford to lose entirely."],
       "guide", "Guide", "Advanced"),
]

# Screen guides: page key (route first segment / stock tab) -> entry.
# Built with the same shape so "Explain this screen" renders identically.
def _s(page, title, aliases, simple, example, watch, route, label):
    e = _e("screen-" + page, title, aliases, simple, example, watch, route, label, "EquityLens")
    e["page"] = page
    return e


SCREENS = [
    _s("home", "Home screen", ["home screen", "home page"], "Your starting point: market snapshot, your watchlist/portfolio shortcuts and entry points to every EquityLens section for the selected market (India/US toggle at the top).", "Switch IND/US at the top — search, movers, Top Picks and screener all follow that market.", ["Figures refresh on their own schedule; check timestamps on market-closed days."], "home", "Home"),
    _s("dashboard", "Dashboard (market pulse)", ["dashboard", "market pulse", "breadth page"], "The market today in one screen: index pulse, advance/decline breadth, sector rotation and mood. Use it to answer 'is this move broad or narrow, and which sectors lead?' before looking at single stocks.", "NIFTY up but breadth negative = heavyweight-led, fragile day.", ["Intraday breadth flips fast; the close matters more than 10 a.m."], "dashboard", "Dashboard"),
    _s("terminal", "Terminal (live charts)", ["terminal", "live chart"], "Live charts with watchlist, drawings and alerts for tracking prices during market hours. Research (verdict, scores, forensics) lives on the Stock page; Terminal is for watching price action.", "Draw a level on Terminal, set an alert, then check the Stock page before acting on it.", ["Live data depends on your broker/data connection in Settings."], "terminal", "Terminal"),
    _s("stock", "Stock page (report)", ["stock page", "stock report", "overview tab"], "The full research report for one company: verdict and 0–100 scores, entry decision, financials, forensics, valuation/fair value, price map, 3·5·10-year scenarios and an AI tab (note, chat, debate, document reader). Start with verdict + scores, then red flags, then valuation.", "Business 84 / Valuation 55 = good company, fair price — read why in strengths and flags.", ["Check data freshness (fetched date) after results season."], "rankings", "Top Picks"),
    _s("chart", "Stock Chart tab (technicals)", ["chart tab", "technicals tab"], "Price chart with trend, moving averages, levels, outlook scenarios and historical analogs (how often price rose after similar setups). It describes conditions, not predictions.", "Above 200-day average with rising breadth is a healthier backdrop than below it — context, not a signal alone.", ["Analog hit-rates are history with sample sizes; small samples mislead."], "guide", "Guide"),
    _s("financials", "Financials tab", ["financials tab", "profit and loss", "balance sheet tab"], "The raw tables: profit & loss, quarters, balance sheet, cash flow, ratios and shareholding, 10+ years where available. Every score in EquityLens is computed from these tables — verify any surprising score here.", "Check last 8 quarters for trend breaks the yearly table hides.", ["Money units: ₹ crore (India) / US$ million (US), stated on the page."], "guide", "Guide"),
    _s("forensics", "Forensics tab", ["forensics tab"], "Accounting-health models: Piotroski F (improving?), Altman Z (bankruptcy risk), Beneish M (manipulation fingerprints) and DuPont (where ROE comes from), with failed checks listed.", "Piotroski 9/9 + Altman safe + Beneish unlikely = clean accounting picture.", ["Some scores are not applicable to banks/finance — shown as unavailable, not zero."], "guide", "Guide"),
    _s("valuation", "Valuation Lab", ["valuation lab", "valuation tab"], "Fair-value range from multiple methods (DCF-style, multiples, P/E bands) with assumptions visible. Compare price with the low–mid–high range and upside to mid; then stress-test the growth assumption.", "Price below low end with clean forensics = margin of safety worth researching.", ["Fair value moves with assumptions — it is a range, not a target price."], "guide", "Guide"),
    _s("pricemap", "Price map tab", ["price map tab"], "Where the stock stands after its move: fall from 52-week high, support/resistance zones with test history, market-vs-sector-vs-stock diagnosis, further-fall cases from its own history, and turn signals with their records.", "Down 30% while sector down 8% = mostly stock-specific; read why-it-fell evidence.", ["Zones are probabilities with track records shown — thin tests (0–2) are weak evidence."], "guide", "Guide"),
    _s("ai", "Stock AI tab", ["ai tab", "research note", "bull vs bear"], "AI tools for this stock: research note, chat, guidance check, bull-vs-bear debate and document reader — all grounded in EquityLens data for the stock, with numbers checked against that data. Provider/model is chosen in Settings → AI.", "Debate judge flags claims the data does not support — read that part first.", ["AI can still be wrong; flagged unverified figures need checking in Financials."], "settings/ai", "Settings → AI"),
    _s("rankings", "Top Picks (Rankings)", ["top picks", "rankings page", "rankings"], "Stocks ranked by EquityLens Overall/Business/Valuation scores from the latest scan, filterable by sector. A research shortlist, not a buy list: open each stock's report and check flags before trusting the rank.", "Sort by Valuation for cheapness, Business for quality — different questions, different lists.", ["Ranks are only as fresh as the last scan (Settings → Scans and data)."], "rankings", "Top Picks"),
    _s("screener", "Screener", ["screener", "how do i use the screener", "screen stocks"], "Filter the universe by your own rules: market cap, P/E, ROCE, growth, debt, scores and more. Start broad (e.g. ROCE > 15, D/E < 0.5, profit CAGR > 10), then tighten; save promising filters and research survivors one by one.", "ROCE>15 + CFO/PAT>0.8 + P/E below own median is a quality-at-fair-price starting screen.", ["Over-filtering finds 2 stocks and false confidence; keep result counts sane."], "screener", "Screener"),
    _s("movers", "Movers", ["movers page", "gainers losers page"], "Biggest gainers/losers, volume shockers and scanner hits for the chosen timeframe, with fundamentals score alongside so hype moves stand out from quality moves.", "Top gainer with weak business score + surveillance flag = caution, not FOMO.", ["One-day movers are mostly noise; check 1M/3M columns for trend."], "movers", "Movers"),
    _s("heatmap", "Heatmap (sectors)", ["heatmap"], "Sector and stock performance as coloured tiles sized by market cap. One glance shows where money is flowing today/this week and whether the move is broad.", "Banks deep green, IT red on a rupee-up day = rotation, not overall strength.", ["Tile size = size, colour = return; don't confuse the two."], "heatmap", "Heatmap"),
    _s("premarket", "Pre-Market brief", ["pre-market", "premarket brief", "opening call"], "Before the open: overnight global cues, factor score for the opening call with its backtest/live record, FII/DII and today's calendar. It estimates the opening gap, not the day's direction.", "Call 'gap-up' driven by NASDAQ + crude down — first 15 minutes confirm or deny it.", ["GIFT Nifty is not in EquityLens data; the brief says so and uses other factors."], "premarket", "Pre-Market"),
    _s("calendar", "Calendar (results & events)", ["calendar page", "results calendar", "economic calendar"], "Upcoming results dates for companies (watchlist first) and economic events (RBI, Fed, CPI, GDP) with forecast vs previous. Plan research around events instead of being surprised by them.", "Your stock reports Thursday: read guidance check before, not after.", ["Dates can shift; exchange filings are final."], "calendar", "Calendar"),
    _s("money", "Smart Money", ["smart money page", "smart money"], "Where big money is moving: bulk/block deals with names, insider trades, delivery %, and ASM/GSM surveillance lists. Signals to investigate, ranked by evidence — not tips.", "Repeated bulk buying by one fund + rising delivery % = accumulation worth researching.", ["Single deals can be reshuffles; look for patterns over weeks."], "money", "Smart Money"),
    _s("fiidii", "FII / DII flows page", ["fii dii page", "flows page"], "Daily and cumulative foreign vs domestic institutional net flows, with history. Shows who is absorbing whose selling and how flows align with index moves.", "FII selling absorbed by DII buying for months = domestic bid under the market.", ["Provisional figures revise; final numbers come later."], "fiidii", "FII / DII"),
    _s("news", "News page", ["news page", "headlines page"], "Market and company headlines gathered in one place. Use it for 'why did it move' context, then verify numbers on the Stock page — headlines compress and sometimes distort.", "Stock down 6% + results-miss headline: open Financials quarters to size the miss.", ["News explains the past; it is priced in within minutes for liquid stocks."], "news", "News"),
    _s("ipo", "IPO page", ["ipo page", "ipo calendar"], "Open, upcoming and recently listed IPOs with price band, subscription, financials, peer valuation and an RHP reader. Judge an IPO like any stock: business, price vs peers, who is selling and why.", "Offer-for-sale heavy + P/E double listed peers = sellers pricing in perfection.", ["Listing gains are not the base case; many IPOs list below issue price."], "ipo", "IPO"),
    _s("patterns", "Patterns & Scanners", ["patterns page", "scanners page", "chart patterns"], "Chart patterns and technical scanners found today across the universe, with the setup named. A pattern is a shape with a historical record, not a promise — combine with fundamentals score shown alongside.", "Breakout pattern + business score 80 is a research candidate; pattern + score 30 is a trade at best.", ["Patterns fail often in sideways markets; check the record/sample size."], "patterns", "Patterns"),
    _s("portfolio", "My Portfolio (x-ray)", ["my portfolio", "portfolio x-ray", "portfolio page"], "Your holdings imported from broker/file, x-rayed: weighted EquityLens score, sector/size concentration, red flags, surveillance, upcoming results per holding. It shows what to research next, never what to sell.", "Top 5 = 70% of value means five decisions decide your returns — know them deeply.", ["Holdings data is only as fresh as the last broker sync/import."], "portfolio", "My Portfolio"),
    _s("funds", "FundLens (mutual funds)", ["fundlens", "funds page", "fund leaders", "compare funds"], "Mutual fund research: search schemes, category leaders, rolling returns, expense ratio, portfolio and overlap, plus ETFs/bonds and a funds guide. Compare within category over 3–5 year rolling periods, direct plans only.", "Two flexi-cap funds with 80% overlap = one fund held twice; check overlap before adding.", ["Past-return rank #1 last year is the weakest reason to buy a fund."], "funds", "FundLens"),
    _s("watch", "Watchlists", ["watchlist page", "watchlists"], "Up to 10 lists of stocks you are tracking, with today's move, scores and alerts context. A watchlist is a research queue: add the 'why' and the price/condition that would make you act.", "Stock on watchlist with entry decision flipping Wait→Enter is your cue to re-read the report.", ["A 100-stock watchlist is no watchlist; prune quarterly."], "watch", "Watchlists"),
    _s("compare", "Compare stocks", ["compare page", "compare stocks"], "Side-by-side EquityLens reports for 2–3 stocks: scores, fair value/upside, forensics, metrics and outlook. Compare within a sector for fairness; cross-sector compares mostly compare industries.", "TCS vs INFY: business scores close, valuation gap decides the research order.", ["Higher score ≠ must buy; check entry decision and flags for each."], "compare", "Compare"),
    _s("guide", "Guide", ["guide page", "help page"], "EquityLens's own manual: what each score, tab and feature means and how it is calculated. Ask AI's knowledge base summarises it; the Guide is the full reference.", "Unsure what a score includes? Guide first, then ask Ask AI to explain simply.", ["Features evolve; Guide matches the installed version."], "guide", "Guide"),
    _s("settings", "Settings", ["settings page", "ai settings", "settings ai"], "Appearance, AI provider/model/keys (including fallback providers), broker connections, scans/data, alerts/Telegram, account/security and updates. AI keys are stored encrypted on your device/server and shown masked; members bring their own keys.", "Add fallback keys (Gemini/NVIDIA/Groq) here so Ask AI keeps answering when the primary provider is rate-limited.", ["Never paste API keys into chat — only into Settings or backend/.env."], "settings/ai", "Settings → AI"),
]

ALL = ENTRIES + SCREENS
_BY_ID = {e["id"]: e for e in ALL}
_BY_PAGE = {e["page"]: e for e in SCREENS}


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9/&+ ]+", " ", (text or "").lower()).strip() + " "


def match(question: str):
    """Best knowledge entry for a question, by longest alias phrase present. None when nothing matches."""
    q = _norm(question)
    best, best_len = None, 0
    for e in ALL:
        for a in e["aliases"]:
            aa = _norm(a).strip()
            if aa and f" {aa} " in q and len(aa) > best_len:
                best, best_len = e, len(aa)
    return best


CONCEPT_INTENT = re.compile(
    r"\b(what (is|are|does|do)|explain|meaning|mean|define|definition|difference between|vs\.?|versus|"
    r"how (does|do|is|are|to) .{0,40}(work|calculated|worked out|scored|ranked|rank|compare|use|read)|how do i\b|how to\b|"
    r"good (roce|roe|roic|pe|p/e)|simply|in simple words|beginner|learn|guide me)\b", re.I)


def is_concept_question(question: str) -> bool:
    """True when the wording asks what something means / how a screen works (not live data)."""
    q = (question or "").strip()
    if not q or len(q) > 220:
        return False
    if CONCEPT_INTENT.search(q):
        return True
    # Bare topic asks: "Piotroski?", "expense ratio", "FII DII meaning" (short, no verb of action)
    words = re.findall(r"[A-Za-z][A-Za-z0-9/&.\-]*", q)
    return len(words) <= 6 and match(q) is not None and not re.search(
        r"\b(today|now|latest|price|return|buy|sell|should|which|best|top|show|give|list)\b", q, re.I)


def screen_guide(page: str):
    return _BY_PAGE.get(re.sub(r"[^a-z]", "", (page or "").lower()))


def card(entry: dict, context: dict | None = None) -> dict:
    """Structured zero-credit card payload for the Ask AI panel (English, backend text only)."""
    ctx = context or {}
    return {"type": "knowledge", "id": entry["id"], "title": entry["title"], "level": entry["level"],
            "simple": entry["simple"], "example": entry["example"], "watch_outs": entry["watch_outs"],
            "route": entry["route"], "route_label": entry["route_label"],
            "context": {k: ctx.get(k) for k in ("page", "symbol", "market") if ctx.get(k)},
            "label": "Knowledge base · 0 credits"}


def answer_text(entry: dict) -> str:
    """Plain-text/markdown version (streamed + copied + history), same content as the card."""
    lines = [f"**{entry['title']}**", "", entry["simple"], "", f"Example: {entry['example']}", "", "Watch out:"]
    lines += [f"- {w}" for w in entry["watch_outs"]]
    if entry["route_label"]:
        lines += ["", f"See it in EquityLens: {entry['route_label']}."]
    lines += ["", "Evidence: EquityLens knowledge base (static explanation, 0 credits)"]
    return "\n".join(lines)
