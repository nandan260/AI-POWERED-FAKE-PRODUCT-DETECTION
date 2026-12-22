// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

contract ProductVerification {

    struct Product {
        string serialNo;
        string manufacturer;
        string seller;
        string consumer;
        string imageHash;
        bool exists;
    }

    mapping(string => Product) public products;

    event ProductRegistered(
        string serialNo,
        string manufacturer,
        string imageHash
    );

    event SellerAssigned(
        string serialNo,
        string seller
    );

    event ConsumerAssigned(
        string serialNo,
        string consumer
    );

    function registerProduct(
        string memory serialNo,
        string memory manufacturer,
        string memory imageHash
    ) public {
        require(bytes(serialNo).length > 0, "Serial number is required");
        require(bytes(imageHash).length > 0, "Image SHA-256 hash is required");
        require(!products[serialNo].exists, "Product already registered");

        products[serialNo] = Product(
            serialNo,
            manufacturer,
            "",
            "",
            imageHash,
            true
        );

        emit ProductRegistered(serialNo, manufacturer, imageHash);
    }

    function assignSeller(
        string memory serialNo,
        string memory seller
    ) public {
        require(products[serialNo].exists, "Product not registered");
        products[serialNo].seller = seller;
        emit SellerAssigned(serialNo, seller);
    }

    function assignConsumer(
        string memory serialNo,
        string memory consumer
    ) public {
        require(products[serialNo].exists, "Product not registered");
        products[serialNo].consumer = consumer;
        emit ConsumerAssigned(serialNo, consumer);
    }

    function verifyProduct(
        string memory serialNo
    )
        public
        view
        returns (
            string memory manufacturer,
            string memory seller,
            string memory consumer,
            string memory imageHash,
            bool exists
        )
    {
        Product memory p = products[serialNo];
        return (
            p.manufacturer,
            p.seller,
            p.consumer,
            p.imageHash,
            p.exists
        );
    }

    function verifyImageHash(
        string memory serialNo,
        string memory uploadedHash
    )
        public
        view
        returns (
            bool matched,
            string memory storedHash,
            bool exists
        )
    {
        Product memory p = products[serialNo];
        if (!p.exists || bytes(p.imageHash).length == 0) {
            return (false, "", p.exists);
        }

        bool isMatch = (
            keccak256(bytes(p.imageHash)) == keccak256(bytes(uploadedHash))
        );
        return (isMatch, p.imageHash, true);
    }
}
