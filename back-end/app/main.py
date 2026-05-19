# main.py - Handles SAP .dat, CSV, and Excel files
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
import io
import re

app = FastAPI()

# Enable CORS for Next.js
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/v1/debug-upload")
async def debug_upload(request):
    body = await request.body()
    headers = dict(request.headers)

    return {
        "headers": headers,
        "content_type": headers.get("content-type"),
        "body_preview": body[:500].decode('utf-8', errors='ignore'),
        "body_length": len(body)
    }

@app.post("/api/v1/upload")
async def upload_file(file: UploadFile = File(...)):
    """
    Upload and parse SAP .dat, CSV, or Excel files
    Returns columns and sample data
    """

    # Read the file
    contents = await file.read()
    filename = file.filename.lower()

    # Determine file type and parse
    if filename.endswith('.dat'):
        # SAP TLOG format
        df = parse_sap_dat_file(contents)
        file_type = "sap_tlog"

    elif filename.endswith('.csv'):
        # Standard CSV
        df = parse_csv_file(contents)
        file_type = "csv"

    elif filename.endswith(('.xlsx', '.xls')):
        # Excel file
        df = parse_excel_file(contents)
        file_type = "excel"

    else:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {filename}")

    # Get column information
    columns = df.columns.tolist()

    # Get first 5 rows as sample
    sample_data = df.head(5).fillna("").to_dict('records')

    return {
        "filename": file.filename,
        "file_type": file_type,
        "total_columns": len(columns),
        "columns": columns,
        "sample_data": sample_data,
        "total_rows": len(df)
    }

# ============================================
# PARSING FUNCTIONS
# ============================================

def parse_sap_dat_file(contents: bytes) -> pd.DataFrame:

    text = contents.decode('utf-8', errors='ignore')
    lines = text.split('\n')

    records = []
    current_transaction = {}

    for line in lines:
        line = line.strip()
        if not line:
            continue

        parts = line.split(',')

        # Header record (starts with Hd)
        if line.startswith('Hd'):
            current_transaction = {
                'transaction_id': parts[0] if len(parts) > 0 else '',
                'transaction_date': parts[1] if len(parts) > 1 else '',
                'start_time': parts[3] if len(parts) > 3 else '',
                'end_time': parts[4] if len(parts) > 4 else '',
                'store_id': parts[5] if len(parts) > 5 else ''
            }

        # Item record (RIP - Regular Item Purchase)
        elif line.startswith('RIP'):
            if len(parts) >= 7:
                # Remove quotes from product name
                product_name = parts[3].strip('"') if len(parts) > 3 else ''

                record = {
                    'transaction_id': current_transaction.get('transaction_id', ''),
                    'transaction_date': current_transaction.get('transaction_date', ''),
                    'record_type': 'ITEM',
                    'line_number': parts[0] if len(parts) > 0 else '',
                    'quantity': int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1,
                    'product_code': parts[2] if len(parts) > 2 else '',
                    'product_name': product_name,
                    'unit_price': float(parts[6]) if len(parts) > 6 else 0,
                    'store_id': current_transaction.get('store_id', '')
                }

                # Calculate line total
                record['line_total'] = record['quantity'] * record['unit_price']
                records.append(record)

        # Discount record (RID)
        elif line.startswith('RID') and current_transaction:
            if len(parts) >= 4:
                discount_amount = float(parts[3]) if len(parts) > 3 else 0
                if discount_amount < 0 and records:
                    # Apply discount to last item
                    records[-1]['discount_applied'] = abs(discount_amount)
                    records[-1]['line_total'] = records[-1]['line_total'] + discount_amount

        # Tender record (RIF - payment)
        elif line.startswith('RIF') and current_transaction:
            if len(parts) >= 7:
                records.append({
                    'transaction_id': current_transaction.get('transaction_id', ''),
                    'transaction_date': current_transaction.get('transaction_date', ''),
                    'record_type': 'PAYMENT',
                    'payment_method': parts[5] if len(parts) > 5 else '',
                    'payment_amount': float(parts[6]) if len(parts) > 6 else 0,
                    'store_id': current_transaction.get('store_id', '')
                })

    if not records:
        # Return empty DataFrame with expected columns
        return pd.DataFrame(columns=[
            'transaction_id', 'transaction_date', 'record_type', 'line_number',
            'quantity', 'product_code', 'product_name', 'unit_price',
            'line_total', 'store_id'
        ])

    return pd.DataFrame(records)

def parse_csv_file(contents: bytes) -> pd.DataFrame:
    """Parse standard CSV file"""

    text = contents.decode('utf-8', errors='ignore')

    # Try to detect delimiter
    first_line = text.split('\n')[0] if text else ''

    if ';' in first_line and ',' not in first_line:
        delimiter = ';'
    elif '\t' in first_line:
        delimiter = '\t'
    else:
        delimiter = ','

    # Parse CSV
    df = pd.read_csv(
        io.StringIO(text),
        delimiter=delimiter,
        encoding='utf-8',
        on_bad_lines='skip'
    )

    return df

def parse_excel_file(contents: bytes) -> pd.DataFrame:
    """Parse Excel file (.xlsx, .xls)"""

    # Read Excel file from bytes
    df = pd.read_excel(io.BytesIO(contents))

    return df

# ============================================
# HEALTH CHECK
# ============================================

@app.get("/api/v1/health")
async def health_check():
    return {"status": "healthy"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)