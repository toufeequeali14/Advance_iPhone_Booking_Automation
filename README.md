# Apple HK iPhone Pre-order Automation

## Run

Windows: double-click `run.bat`  or just enter in terminal `run.sh`
macOS / Linux: `chmod +x run.sh && ./run.sh`

Dashboard opens at http://127.0.0.1:8000

## Manual setup

```bash
python -m venv venv
venv\Scripts\activate            # Windows
source venv/bin/activate         # macOS / Linux

pip install -r requirements.txt  # or: pip install playwright playwright-stealth fastapi uvicorn
playwright install chromium

python api_server.py
```

## Data files (comma-separated, no header)

`addresses.csv`
```
firstName,lastName,street,street2,email,mobilePhone
```

`cards.csv`
```
cardNumber,MM/YY,cvv,nameOnCard
```

`proxies.csv`: one proxy per line.

You can also upload these from the dashboard (Resources page).
