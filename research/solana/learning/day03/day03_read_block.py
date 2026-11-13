import json
import csv
import urllib.request
import urllib.error

slot = 465307428
target_signature = (
    "3GG18gRjTfg2dgy2em6KEmeG7tv5K4Sv5ciJHWkFfAyYsC29RRGo7Xhg"
    "DogASqtC4g13TFUPr7fhKbfnuBTGwDFA"
)

rpc_url = "https://api.mainnet-beta.solana.com"

payload = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "getBlock",
    "params": [
        slot,
        {
            "encoding": "json",
            "transactionDetails": "signatures",
            "commitment": "finalized",
            "maxSupportedTransactionVersion": 1,
            "rewards": False
        }
    ]
}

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
    raise SystemExit(1)
except Exception as e:
    print("Connection Error:", e)
    raise SystemExit(1)

if "error" in data:
    print("RPC Error:", data["error"])
    raise SystemExit(1)

block = data.get("result")
if block is None:
    print("Không lấy được block ở RPC/commitment này.")
    raise SystemExit(1)

signatures = block.get("signatures")
if signatures is None:
    print("RPC không trả danh sách signatures.")
    raise SystemExit(1)

print("Slot:", slot)
print("Blockhash:", block.get("blockhash"))
print("Total transactions:", len(signatures))

if target_signature in signatures:
    index = signatures.index(target_signature)
    print("Target transaction index:", index)
    print("\nGiao dịch lân cận:")
    for i in range(max(0, index - 1),
                   min(len(signatures), index + 2)):
        label = "TARGET" if i == index else "NEIGHBOR"
        print(f"[{i}] {label}: {signatures[i]}")
else:
    print("Target signature không nằm trong danh sách trả về.")

with open("block_transactions.csv", "w",
          newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow(["slot", "tx_index", "signature"])
    for i, signature in enumerate(signatures):
        writer.writerow([slot, i, signature])

print("Đã lưu block_transactions.csv")