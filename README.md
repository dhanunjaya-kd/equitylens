<h1 align="center"><img src="docs/banner.svg" width="100%" alt="EquityLens — Stock research for India and the US"></h1>

<p align="center">
  <strong><a href="https://github.com/dhanunjaya-kd/equitylens/releases/latest/download/EquityLens-Setup-x64.exe">Download for Windows</a></strong> ·
  <a href="#macos-and-linux">macOS and Linux</a> ·
  <a href="#phone-access">Phone access</a> ·
  <a href="https://github.com/dhanunjaya-kd/equitylens/releases">Release notes</a>
</p>

**EquityLens helps you decide which companies deserve a closer look.** Explore Indian and US stocks, check business performance against the share price and see how a different growth assumption changes your estimate. You can also compare funds and track your portfolio.

## A visual tour

![Start with the Heatmap, read the stock report, test growth in Valuation Lab and save a company to your Watchlist.](docs/pipeline.svg)

*These screenshots use demo data. Select any screenshot to see the details at full size.*

### 1. Which sectors rose while most stocks fell?

Choose **IND** or **US**. On the **Dashboard**, look at **Breadth** to count how many stocks rose or fell. Then open **Heatmap**, group by **Sector** and set **Box size** to **Equal** so every stock gets the same space.

| Dashboard · 19 up, 22 down | Heatmap · 4 of 5 banks rose |
| :---: | :---: |
| [![The dashboard shows a market pulse of 43 and 22 declines against 19 advances.](docs/tour/dashboard.png)](docs/tour/dashboard.png) | [![The sector heatmap shows four green tiles and one red tile in Banks.](docs/tour/sectors.png)](docs/tour/sectors.png) |

In this example, **Banks gained 1.26%** even though only 19 of 41 stocks rose across the market. Select a tile and choose **Open stock**, or press <kbd>Ctrl</kbd> + <kbd>K</kbd> and search by name or symbol.

### 2. Is a strong business also attractively priced?

Open **Overview** in a stock report. The demo company, **Test Industries**, scores **84** for business quality and **55** for valuation.

[![Test Industries scores 78 overall, 84 for its business and 55 for valuation. Its verdict is high quality, fairly priced.](docs/tour/scorecard.png)](docs/tour/scorecard.png)

A profitable company can still be expensive. In **Financials**, check whether operating cash flow kept pace with profit. In **Valuation Lab**, see how much future growth the share price might require.

### 3. What if earnings grow more slowly?

The discounted cash flow (DCF) model estimates what future earnings are worth today. Under **Valuation Lab → Your DCF**, move **Growth, years 1–5** from **13.5%** to **9.5%**. Leave the required return at 12% and keep the later growth assumptions unchanged.

| 13.5% growth → ₹1,226 per share | 9.5% growth → ₹1,042 per share |
| :---: | :---: |
| [![The initial discounted cash flow estimate is ₹1,226 at 13.5% annual growth for five years.](docs/tour/dcf.png)](docs/tour/dcf.png) | [![Lowering annual growth to 9.5% reduces the estimate to ₹1,042 with the same required return.](docs/tour/dcf-slower.png)](docs/tour/dcf-slower.png) |

**Changing one assumption lowered the estimate by ₹184 per share, about 15%.** The sensitivity table below the sliders lets you check several growth rates and required returns at once.

### 4. How do I follow up?

Select **☆** on the report to save the company to your **Watchlist**. Use **Compare** to put up to four companies side by side. Export a **PDF report** to keep a copy of the figures you reviewed before the next results announcement.

## Explore the rest of the app

| If you want to… | Open | What to look for |
| --- | --- | --- |
| Find companies | **Top Picks** and **Screener** | Rank companies, filter by profitability or growth and save a screen. |
| Investigate a warning | **Forensics** and **Ownership** | Check cash conversion, borrowing and changes in ownership. |
| Study a price move | **Terminal**, **Scanners** and **Price map** | Review candles, volume, breakouts and how often a price level held. |
| Follow market activity | **Smart Money**, **News**, **Calendar** and **IPO research** | Track large trades, company results, upcoming offers and past listings. |
| Compare investments | **Fund Lens**, **Compare Funds**, **ETF Desk** and **Bond Desk** | Check costs, drawdowns, overlapping holdings, tracking, yields and maturities. |
| Review your holdings | **My Portfolio** and **My Funds** | Import a CSV or Excel file or connect a supported account for read-only tracking. |

New to research? **Beginner guide** includes a glossary and a report checklist. With **Ask AI** enabled, try asking “Why did margins fall while sales grew?” and compare the answer with the quarterly figures.

## When do the numbers update?

Click an index, volatility, gold, silver or crude card at the top of the page to open its chart. Indices include a 5-minute view for the latest session. Switch to **Candles** where open, high, low and close prices are available. For gold and silver, **India** shows published domestic rates. **World ₹** and **World $** show futures prices in the selected currency. Press **Esc** or use the close button to return to the page.

EquityLens refreshes in the background while it’s running and connected. Market-wide prices and rankings follow each market’s latest completed trading session. News and intraday views update on their own schedules.

With **Settings → Scans → Auto** enabled, **Smart Money · NSE** checks for late reports every 15 minutes and checks again hourly after the reports arrive. Dashboard Breadth verifies the date inside the NSE file. If the exchange repeats an earlier file on a holiday, the dashboard keeps the verified session date and labels any limited coverage.

Open **Smart Money → Bulk & Block Deals** to see daily activity. Pick a session, move between dates or return to the latest report. Each entry shows its date, client, side, quantity, price and value. The app checks the last 30 calendar days for missed reports and keeps older saved sessions. A trade reported in both files counts once in the combined view.

After time offline, the app shows saved results while it catches up. **Check the date on a figure** before using it. Coverage varies by market and some prices may be delayed.

## Get started

### Windows

1. [Download EquityLens-Setup-x64.exe](https://github.com/dhanunjaya-kd/equitylens/releases/latest/download/EquityLens-Setup-x64.exe) for Windows 10 or 11 (64-bit).
2. Run the installer and open **EquityLens**. Create a profile or choose your existing data folder.
3. Pick a market and search for your first company.

Already installed? Open **Settings → Updates → Check for updates**. When a new version is available, select **Update & restart**.

The Windows updater resumes interrupted downloads when the server supports it. After you install this updater, it can download just the changed files when upgrading from the previous release. It verifies each reused file and falls back to the full package if a file is missing or changed. Older versions still download the full ZIP to get this updater.

### macOS and Linux

Install Git and Python 3.11 or newer. In Terminal, run the following commands.

```sh
git clone https://github.com/dhanunjaya-kd/equitylens.git
cd equitylens
./start.sh
```

EquityLens opens at [localhost:8600](http://localhost:8600). Run `./start.sh stop` to stop the background service.

### Phone access

On the host computer, open **Settings → Account and security** to set up sign-in and invite people. Connect your phone to the same Wi-Fi, then scan the QR code under **Use on your phone**. Keep EquityLens running on the host computer. The [phone and hosting guide](docs/CLOUD_AND_PHONE.md) covers remote access.

---

EquityLens is a research tool and cannot place orders. Estimates depend on your assumptions. Financial results can be revised and historical performance does not guarantee future returns.

[Report an issue](https://github.com/dhanunjaya-kd/equitylens/issues)
