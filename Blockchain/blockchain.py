import hashlib
import json
from pathlib import Path
from web3 import Web3

# Connect to local Ganache RPC
RPC_URL = "http://127.0.0.1:7545"
w3 = Web3(Web3.HTTPProvider(RPC_URL))

contract_info_path = Path(__file__).resolve().parent / "contract_info.json"
contract = None
_last_contract_address = None


def calculate_image_hash(image_path):
    """Calculate lowercase SHA-256 hex digest of an image file."""
    sha256 = hashlib.sha256()
    with open(image_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    return sha256.hexdigest().lower()


def get_contract():
    global contract, _last_contract_address
    try:
        if contract_info_path.exists():
            with open(contract_info_path, "r", encoding="utf-8") as file:
                info = json.load(file)
            addr = Web3.to_checksum_address(info["address"])
            if contract is None or addr != _last_contract_address:
                contract = w3.eth.contract(address=addr, abi=info["abi"])
                _last_contract_address = addr
    except Exception as e:
        print("Error loading contract:", e)
    return contract


get_contract()


def check_blockchain():
    if not w3.is_connected():
        raise ConnectionError(
            "Ganache is not running at http://127.0.0.1:7545."
        )


def get_account():
    check_blockchain()
    accounts = w3.eth.accounts
    if not accounts:
        raise RuntimeError("No accounts found in Ganache.")
    return accounts[0]


def send_transaction(function_call):
    """Send a transaction using the first Ganache account."""
    account = get_account()
    tx_hash = function_call.transact({"from": account, "gas": 500000})
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
    if receipt["status"] != 1:
        raise RuntimeError("Blockchain transaction failed.")
    return tx_hash.hex()


def register_product(serial_no, manufacturer, image_hash=""):
    c = get_contract()
    clean_hash = str(image_hash or "").strip().lower()
    return send_transaction(
        c.functions.registerProduct(str(serial_no), str(manufacturer), clean_hash)
    )


def assign_seller(serial_no, seller):
    c = get_contract()
    return send_transaction(
        c.functions.assignSeller(str(serial_no), str(seller))
    )


def assign_consumer(serial_no, consumer):
    c = get_contract()
    return send_transaction(
        c.functions.assignConsumer(str(serial_no), str(consumer))
    )


def verify_product(serial_no):
    check_blockchain()
    c = get_contract()
    if c is None:
        return {
            "manufacturer": "",
            "seller": "",
            "consumer": "",
            "image_hash": "",
            "exists": False,
        }

    manufacturer, seller, consumer, image_hash, exists = (
        c.functions.verifyProduct(str(serial_no)).call()
    )

    return {
        "manufacturer": manufacturer,
        "seller": seller,
        "consumer": consumer,
        "image_hash": image_hash,
        "exists": exists,
    }


def verify_image_hash(serial_no, uploaded_hash):
    """Compare uploaded image SHA-256 hash against the on-chain registered hash."""
    check_blockchain()
    c = get_contract()
    clean_hash = str(uploaded_hash or "").strip().lower()
    if c is None:
        return {
            "matched": False,
            "stored_hash": "",
            "uploaded_hash": clean_hash,
            "exists": False,
            "status": "PRODUCT NOT FOUND ON BLOCKCHAIN",
        }

    matched, stored_hash, exists = (
        c.functions.verifyImageHash(str(serial_no), clean_hash).call()
    )

    if not exists:
        status = "PRODUCT NOT FOUND ON BLOCKCHAIN"
    elif matched:
        status = "IMAGE HASH MATCH"
    else:
        status = "IMAGE HASH MISMATCH – POSSIBLE TAMPERING"

    return {
        "matched": bool(matched),
        "stored_hash": stored_hash,
        "uploaded_hash": clean_hash,
        "exists": bool(exists),
        "status": status,
    }
