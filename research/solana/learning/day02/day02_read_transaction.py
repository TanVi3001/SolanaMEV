
import json
import urllib.request
import urllib.error

# 1. Transaction Signature của bạn
signature = "3GG18gRjTfg2dgy2em6KEmeG7tv5K4Sv5ciJHWkFfAyYsC29RRGo7XhgDogASqtC4g13TFUPr7fhKbfnuBTGwDFA"

# 2. Solana Mainnet RPC
rpc_url = "https://api.mainnet-beta.solana.com"

# 3. Tạo yêu cầu lấy thông tin transaction
payload = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "getTransaction",
    "params": [
        signature,
        {
            "encoding": "jsonParsed",
            "commitment": "finalized",
            "maxSupportedTransactionVersion": 1
        }
    ]
}

# 4. Gửi yêu cầu đến Solana RPC
try:
    req = urllib.request.Request(
        rpc_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)

except urllib.error.HTTPError as e:
    print("HTTP Error:", e.code)
    if e.code == 429:
        print("RPC bị giới hạn lượt truy vấn.")
    raise SystemExit(1)

except Exception as e:
    print("Lỗi kết nối:", e)
    raise SystemExit(1)

# 5. Kiểm tra kết quả trả về
if "error" in data:
    print("RPC Error:", data["error"])
    raise SystemExit(1)

tx = data.get("result")

if tx is None:
    print("Chưa lấy được transaction từ RPC này.")
    raise SystemExit(1)

# 6. Đọc thông tin giao dịch
meta = tx.get("meta")
message = tx["transaction"]["message"]

print("\n========== SOLANA TRANSACTION ==========")

print("Signature:", signature)
print("Slot:", tx["slot"])
print("Version:", tx.get("version"))
print("Block Time:", tx.get("blockTime"))

if meta is None:
    print("Status: Unknown")
else:
    status = (
        "Success"
        if meta.get("err") is None
        else "Failed"
    )
    print("Status:", status)
    print("Fee:", meta.get("fee"), "lamports")
    print("Compute Units:", meta.get("computeUnitsConsumed"))

print("\n========== INSTRUCTIONS ==========")

instructions = message.get("instructions", [])

print("Total Instructions:", len(instructions))

for i, instruction in enumerate(instructions):
    print(f"\nInstruction {i + 1}:")
    print(json.dumps(instruction, indent=2))

# 7. Hiển thị biến động token
if meta is not None:
    print("\n========== TOKEN BALANCES ==========")

    print("\nBefore:")
    print(json.dumps(
        meta.get("preTokenBalances", []),
        indent=2
    ))

    print("\nAfter:")
    print(json.dumps(
        meta.get("postTokenBalances", []),
        indent=2
    ))

# 8. Lưu toàn bộ JSON
with open("transaction_raw.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

print("\n========================================")
print("Da luu thanh cong: transaction_raw.json")
