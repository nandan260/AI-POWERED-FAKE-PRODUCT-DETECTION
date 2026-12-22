import hashlib
import json
import sqlite3
from pathlib import Path
from solcx import compile_source, install_solc
from web3 import Web3

RPC_URL = "http://127.0.0.1:7545"
w3 = Web3(Web3.HTTPProvider(RPC_URL))


def calculate_image_hash(image_path):
    sha256 = hashlib.sha256()
    with open(image_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    return sha256.hexdigest().lower()


def compile_contract(contract_path):
    install_solc("0.8.19")
    with open(contract_path, "r", encoding="utf-8") as file:
        contract_source = file.read()

    compiled_sol = compile_source(
        contract_source,
        output_values=["abi", "bin"],
        solc_version="0.8.19",
    )
    _, contract_interface = compiled_sol.popitem()
    return contract_interface


def deploy():
    if not w3.is_connected():
        raise ConnectionError(
            f"Ganache is not running at {RPC_URL}. Please start Ganache first."
        )

    account = w3.eth.accounts[0]
    base_dir = Path(__file__).resolve().parent
    contract_path = base_dir / "contract.sol"
    info_path = base_dir / "contract_info.json"

    contract_interface = compile_contract(contract_path)

    ProductVerification = w3.eth.contract(
        abi=contract_interface["abi"],
        bytecode=contract_interface["bin"],
    )

    tx_hash = ProductVerification.constructor().transact({
        "from": account,
        "gas": 5000000,
    })
    tx_receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
    if tx_receipt["status"] != 1:
        raise RuntimeError("Contract deployment failed.")

    contract_address = tx_receipt.contractAddress

    with open(info_path, "w", encoding="utf-8") as file:
        json.dump(
            {
                "address": contract_address,
                "abi": contract_interface["abi"],
            },
            file,
            indent=4,
        )

    print("Contract deployed successfully!")
    print("Contract Address:", contract_address)
    print("Saved details to:", info_path)

    # Sync existing SQLite products (including image SHA-256 hashes!) onto the new contract
    db_path = base_dir.parent / "database.db"
    img_dir = base_dir.parent / "static" / "product_images"
    if db_path.exists():
        conn = sqlite3.connect(db_path, timeout=30)
        cursor = conn.cursor()

        # Ensure image_hash column exists
        cols = [r[1] for r in cursor.execute("PRAGMA table_info(products)").fetchall()]
        if "image_hash" not in cols:
            cursor.execute("ALTER TABLE products ADD COLUMN image_hash TEXT")
            conn.commit()

        cursor.execute(
            "SELECT id, brand, serial_no, original_image, current_owner_type, current_owner_id, image_hash "
            "FROM products ORDER BY id ASC"
        )
        db_products = cursor.fetchall()

        contract_instance = w3.eth.contract(
            address=contract_address,
            abi=contract_interface["abi"],
        )

        synced_count = 0
        for p_id, brand, serial_no, original_image, owner_type, owner_id, existing_hash in db_products:
            serial_no_str = str(serial_no).strip()
            brand_str = str(brand or "Brand").strip()

            img_hash = (existing_hash or "").strip().lower()
            if original_image:
                img_path = img_dir / original_image
                if img_path.exists():
                    img_hash = calculate_image_hash(img_path)
                    cursor.execute(
                        "UPDATE products SET image_hash = ? WHERE id = ?",
                        (img_hash, p_id),
                    )
            if not img_hash:
                img_hash = hashlib.sha256(f"LEGACY-{serial_no_str}".encode()).hexdigest()

            # Check if already registered
            _, _, _, _, exists = contract_instance.functions.verifyProduct(serial_no_str).call()
            if not exists:
                tx = contract_instance.functions.registerProduct(
                    serial_no_str, brand_str, img_hash
                ).transact({"from": account, "gas": 500000})
                w3.eth.wait_for_transaction_receipt(tx)
                cursor.execute(
                    "UPDATE products SET blockchain_tx = ? WHERE id = ?",
                    (tx.hex(), p_id),
                )

            # Sync seller assignment
            cursor.execute(
                """
                SELECT s.shop_name
                FROM ownership_history h
                JOIN sellers s ON h.to_owner_id = s.id
                WHERE h.product_id = ? AND h.to_owner_type = 'Seller'
                ORDER BY h.id DESC LIMIT 1
                """,
                (p_id,),
            )
            s_row = cursor.fetchone()
            seller_name = s_row[0] if s_row else None
            if not seller_name and owner_type == "Seller" and owner_id:
                cursor.execute("SELECT shop_name FROM sellers WHERE id = ?", (owner_id,))
                s_fallback = cursor.fetchone()
                if s_fallback:
                    seller_name = s_fallback[0]

            if seller_name:
                tx_s = contract_instance.functions.assignSeller(
                    serial_no_str, str(seller_name)
                ).transact({"from": account, "gas": 500000})
                w3.eth.wait_for_transaction_receipt(tx_s)

            # Sync consumer assignment
            cursor.execute(
                """
                SELECT c.full_name
                FROM ownership_history h
                JOIN consumers c ON h.to_owner_id = c.id
                WHERE h.product_id = ? AND h.to_owner_type = 'Consumer'
                ORDER BY h.id DESC LIMIT 1
                """,
                (p_id,),
            )
            c_row = cursor.fetchone()
            consumer_name = c_row[0] if c_row else None
            if not consumer_name and owner_type == "Consumer" and owner_id:
                cursor.execute("SELECT full_name FROM consumers WHERE id = ?", (owner_id,))
                c_fallback = cursor.fetchone()
                if c_fallback:
                    consumer_name = c_fallback[0]

            if consumer_name:
                tx_c = contract_instance.functions.assignConsumer(
                    serial_no_str, str(consumer_name)
                ).transact({"from": account, "gas": 500000})
                w3.eth.wait_for_transaction_receipt(tx_c)

            synced_count += 1
            print(f"  Synced #{serial_no_str} | hash={img_hash[:16]}... | seller={seller_name} | consumer={consumer_name}")

        conn.commit()
        conn.close()
        print(f"Synchronized {synced_count} existing database product(s) to new contract.")


if __name__ == "__main__":
    deploy()
