
from solcx import compile_source, install_solc
from web3 import Web3
import json
from pathlib import Path

# Connect to local Ganache
w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:7545"))

if not w3.is_connected():
    raise ConnectionError(
        "Ganache is not running at http://127.0.0.1:7545"
    )

# Use the first Ganache account
account = w3.eth.accounts[0]

# Find files inside the Blockchain folder
base_dir = Path(__file__).resolve().parent
contract_path = base_dir / "contract.sol"
info_path = base_dir / "contract_info.json"

# Compile the Solidity contract
install_solc("0.8.19")

with open(contract_path, "r", encoding="utf-8") as file:
    contract_source = file.read()

compiled_sol = compile_source(
    contract_source,
    output_values=["abi", "bin"],
    solc_version="0.8.19"
)

contract_id, contract_interface = compiled_sol.popitem()

ProductVerification = w3.eth.contract(
    abi=contract_interface["abi"],
    bytecode=contract_interface["bin"]
)

# Deploy the contract to Ganache
tx_hash = ProductVerification.constructor().transact({
    "from": account,
    "gas": 5000000
})

tx_receipt = w3.eth.wait_for_transaction_receipt(tx_hash)

if tx_receipt["status"] != 1:
    raise RuntimeError("Contract deployment failed.")

contract_address = tx_receipt.contractAddress

# Save details where blockchain.py expects them
with open(info_path, "w", encoding="utf-8") as file:
    json.dump({
        "address": contract_address,
        "abi": contract_interface["abi"]
    }, file, indent=4)

print("Contract deployed successfully!")
print("Contract Address:", contract_address)
print("Saved details to:", info_path)

# Automatically synchronize existing database products onto the new contract
db_path = base_dir.parent / "database.db"
if db_path.exists():
    try:
        import sqlite3
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT id, brand, serial_no, current_owner_type, current_owner_id, status FROM products")
        db_products = cursor.fetchall()

        contract_instance = w3.eth.contract(
            address=contract_address,
            abi=contract_interface["abi"]
        )

        synced_count = 0
        for prod in db_products:
            p_id, brand, serial_no, owner_type, owner_id, status = prod
            serial_no_str = str(serial_no).strip()
            brand_str = str(brand or "Brand").strip()

            # 1. Register product
            tx = contract_instance.functions.registerProduct(serial_no_str, brand_str).transact({
                "from": account,
                "gas": 500000
            })
            w3.eth.wait_for_transaction_receipt(tx)

            # 2. Check seller assignment
            cursor.execute("""
                SELECT s.shop_name 
                FROM ownership_history h 
                JOIN sellers s ON h.to_owner_id = s.id 
                WHERE h.product_id = ? AND h.to_owner_type = 'Seller' 
                ORDER BY h.id DESC LIMIT 1
            """, (p_id,))
            s_row = cursor.fetchone()
            seller_name = s_row[0] if s_row else None
            if not seller_name and owner_type == "Seller" and owner_id:
                cursor.execute("SELECT shop_name FROM sellers WHERE id = ?", (owner_id,))
                s_fallback = cursor.fetchone()
                if s_fallback:
                    seller_name = s_fallback[0]

            if seller_name:
                tx_s = contract_instance.functions.assignSeller(serial_no_str, str(seller_name)).transact({
                    "from": account,
                    "gas": 500000
                })
                w3.eth.wait_for_transaction_receipt(tx_s)

            # 3. Check consumer assignment
            cursor.execute("""
                SELECT c.full_name 
                FROM ownership_history h 
                JOIN consumers c ON h.to_owner_id = c.id 
                WHERE h.product_id = ? AND h.to_owner_type = 'Consumer' 
                ORDER BY h.id DESC LIMIT 1
            """, (p_id,))
            c_row = cursor.fetchone()
            consumer_name = c_row[0] if c_row else None
            if not consumer_name and owner_type == "Consumer" and owner_id:
                cursor.execute("SELECT full_name FROM consumers WHERE id = ?", (owner_id,))
                c_fallback = cursor.fetchone()
                if c_fallback:
                    consumer_name = c_fallback[0]

            if consumer_name:
                tx_c = contract_instance.functions.assignConsumer(serial_no_str, str(consumer_name)).transact({
                    "from": account,
                    "gas": 500000
                })
                w3.eth.wait_for_transaction_receipt(tx_c)

            synced_count += 1

        conn.close()
        print(f"Synchronized {synced_count} existing database product(s) to new contract.")
    except Exception as e:
        print("Warning: Database sync to blockchain failed:", e)
