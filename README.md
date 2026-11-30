# MediVoice AI — Voice Billing Demo

## What it does
- Say **Add bill** to open a draft invoice.
- Say **Add Paracetamol quantity 2** to add an item.
- Say **Show bill** to review items and total.
- Say **Generate bill** to calculate and review the draft.
- Say **Confirm bill** to save the invoice and deduct stock.
- Say **Cancel bill** to discard the draft without changing stock.
- Type commands if browser speech recognition is unavailable.

## Run on Windows (PowerShell)
```powershell
cd D:\path\to\MediVoice_Bill_Project
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```
Open http://127.0.0.1:8000 in Chrome or Edge.
Keep the terminal running.

## Notes
This is a local demonstration with fictional sample inventory and SQLite storage.
Browser voice recognition depends on Chrome/Edge microphone permission and network/browser support.
It is not production pharmacy software and does not provide medical advice.
