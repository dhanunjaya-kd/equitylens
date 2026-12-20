# EquityLens

**Research Indian and US stocks, compare funds and follow your portfolio in one app.**

Start with a company name or ticker. EquityLens brings its financial history, valuation, price chart and warning signs into a single report. You can compare the company with its peers, test your assumptions and save it to a watchlist for the next results day.

[Download for Windows](https://github.com/dhanunjaya-kd/equitylens/releases/latest) · [macOS and Linux](#macos-and-linux) · [Release notes](https://github.com/dhanunjaya-kd/equitylens/releases) · [Report an issue](https://github.com/dhanunjaya-kd/equitylens/issues)

## Your first stock report

1. Choose **IND** or **US** and search for a company. On a desktop, press **Ctrl + K** to jump to search.
2. Read the **Overview**. Check the reasons for the verdict, then look at sales, profit, cash flow and debt over several years.
3. Open **Valuation Lab**. Change the growth assumption and see how the estimated value moves. Compare that range with the current price.
4. Check the **Price map** for levels where the stock has previously bounced or turned down. Look at how often those levels held.
5. Select the **star** to save the stock. Use **Compare** to review up to four companies side by side.

For example, if two companies report similar profit growth, compare their operating cash flow and borrowing. One may be collecting cash from customers faster while the other needs more debt. The financial statements help explain a difference that a growth ranking alone can miss.

## What you can explore

| Question | Where to look | What you can do |
| --- | --- | --- |
| What moved today? | Dashboard, Pre-market, Market Movers, Heatmap | Check the market direction, see which sectors led and change the time period to separate a daily move from a longer trend. |
| Which companies merit a closer look? | Top Picks, Screener | Rank companies by quality, valuation or growth. Narrow the list with your own filters and save a screen. |
| How strong is the business? | Stock report, Forensics | Review margins, returns on capital, cash conversion, leverage and accounting warnings. |
| What does the price assume? | Valuation Lab, Scenarios | Explore a range of valuations and compare possible outcomes over 3, 5 and 10 years. |
| How is the stock trading? | Terminal, Scanners, Chart patterns | Study candles, volume, momentum and breakouts. Inspect the historical record for a signal where available. |
| Who is buying or selling? | Smart Money, FII / DII | Follow institutional activity, large trades and ownership changes. |
| What is coming up? | News, Calendar, IPO research | Track company results, economic events, new offers and past listing performance. |
| How much do my holdings overlap? | My Portfolio, My Funds, Compare Funds | Review concentration, compare returns over common dates and identify companies held by multiple funds. |
| What else can I compare? | Fund Lens, Category Leaders, ETF Desk, Bond Desk | Explore fund costs, recurring investments, drawdowns, ETF tracking, bond yields and maturities. |

Coverage varies by market and instrument. **Beginner guide** includes a glossary and a checklist for reading a report. **Ask AI** is optional. Try asking “Why did margins fall while sales grew?” and check the answer against the quarterly figures. You can also export stock and fund research as PDF reports.

## How EquityLens works

- **Company analysis** uses the same scoring rules across companies. The report separates business quality from valuation, so you can see why a profitable company might still look expensive.
- **Scenarios** show what different assumptions about growth and valuation would mean for future returns. A change in those assumptions can change the outcome substantially.
- **Automatic updates** keep the last available results on screen while new figures are prepared. Market-wide prices and rankings follow the latest completed trading session for each market. News, intraday views and company results update on their own schedules.
- **Returning after a break** brings the app up to date when it is running and connected again. The first launch can take longer while historical information becomes available. Check the date on a figure before using it, especially after time offline.

## Get started

### Windows

1. Open the [latest release](https://github.com/dhanunjaya-kd/equitylens/releases/latest) and select **EquityLens-Setup-x64.exe** under **Assets**.
2. Run the installer on Windows 10 or 11 (64-bit). Choose a new profile for a first installation or select your existing EquityLens data folder.
3. Open **EquityLens** from the Start menu or desktop. Pick your market and search for a stock.

### macOS and Linux

With Python 3.11 or newer and Git installed, run the following commands in Terminal.

```sh
git clone https://github.com/dhanunjaya-kd/equitylens.git
cd equitylens
./start.sh
```

The app opens at [localhost:8600](http://localhost:8600). Run `./start.sh stop` to stop the background service.

### Phone and account setup

Open **Settings → Account and security** on the host computer to set up sign-in and invite people. For phone access, connect to the same Wi-Fi and use the QR code in **Use on your phone**. The host needs to stay on with EquityLens running. See the [phone and hosting guide](docs/CLOUD_AND_PHONE.md) for remote access.

You can upload holdings as a CSV or Excel file or connect a supported account for read-only portfolio tracking. EquityLens cannot place orders. Open **Settings → Updates** to check for a new app version.

---

EquityLens is a research tool. Prices can be delayed, financial results can be revised and historical performance does not guarantee future returns. Review the risks and assumptions before making an investment decision.
