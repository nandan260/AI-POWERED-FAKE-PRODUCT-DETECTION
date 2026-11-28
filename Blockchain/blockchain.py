
from web3 import Web3
import json
from pathlib import Path

# Connect to local Ganache
RPC_URL = "http://127.0.0.1:7545"
w3 = Web3(Web3.HTTPProvider(RPC_URL))

# Load contract details
contract_info_path = Path(__file__).resolve().parent / "contract_info.json"
contract = None
_last_contract_address = None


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


# Initialize at import if possible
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

    tx_hash = function_call.transact({"from": account})
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)

    if receipt["status"] != 1:
        raise RuntimeError("Blockchain transaction failed.")

    return tx_hash.hex()


def register_product(serial_no, manufacturer):
    c = get_contract()
    return send_transaction(
        c.functions.registerProduct(str(serial_no), str(manufacturer))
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
        return {"manufacturer": "", "seller": "", "consumer": "", "exists": False}

    manufacturer, seller, consumer, exists = (
        c.functions.verifyProduct(str(serial_no)).call()
    )

    return {
        "manufacturer": manufacturer,
        "seller": seller,
        "consumer": consumer,
        "exists": exists
    }
