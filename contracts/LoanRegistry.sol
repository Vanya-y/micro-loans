// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

contract LoanRegistry {
    enum Status { None, Approved, Rejected, Funded, Repaying, Closed, Defaulted, Offered, Accepted, Declined, Legacy }
    struct Entry { bytes32 digest; uint256 loan; Status status; uint256[7] amounts; bytes32 agreement; }
    // Integer paise, annual rate in basis points. Only explicitly migrated approvals may skip consent.
    struct Terms { uint256 principal; uint256 rate; uint256 months; uint256 emi; uint256 total; uint256 paid; uint256 installments; bytes32 agreement; }
    mapping(uint256 => Terms) public terms;
    // Per-loan simulated subaccounts, never real currency. Wallet snapshots
    // cap withdrawals and account for off-contract top-ups and other loans.
    struct Cash { uint256 lender; uint256 borrower; }
    mapping(uint256 => Cash) public cash;
    event Transfer(uint256 indexed loan, bool toBorrower, uint256 paise);

    mapping(bytes32 => bool) private legacy;
    constructor(bytes32[] memory historical) {
        for(uint256 i; i<historical.length; i++) legacy[historical[i]]=true;
    }
    function remaining(uint256 id) external view returns(uint256) {
        return terms[id].total - terms[id].paid;
    }
    function installment(uint256 principal,uint256 rate,uint256 months) public pure returns(uint256) {
        require(principal>0 && principal<=100000000 && months>0 && months<=60 && rate>0 && rate<=6000,"bad terms");
        uint256 unit=1e18;
        uint256 factor=unit;
        for(uint256 i; i<months; i++) factor=factor*(120000+rate)/120000;
        uint256 denom=120000*(factor-unit);
        return (principal*rate*factor+denom/2)/denom;
    }
    function earlyPayoff(uint256 id) public view returns(uint256 balance, uint256 fee) {
        Terms storage t = terms[id];
        require(statusOf[id]==Status.Repaying && t.installments>0 && t.installments<t.months, "not eligible");
        balance = t.principal;
        for(uint256 i=0; i<t.installments; i++){
            balance = balance + (balance*t.rate+60000)/120000 - t.emi;
        }
        fee = (balance*3+50)/100;
    }

    function account(Entry calldata e,Status old) private {
        Terms storage t=terms[e.loan];
        uint256[7] calldata a=e.amounts;
        if(e.status==Status.Approved || e.status==Status.Legacy){
            if(e.status==Status.Legacy) require(legacy[e.digest],"unrecognized legacy entry");
            uint256 emi=installment(a[0],a[1],a[2]);
            require(a[3]==emi,"wrong EMI");
            t.principal=a[0]; t.rate=a[1]; t.months=a[2]; t.emi=emi;
            uint256 balance=a[0];
            for(uint256 i=1; i<=a[2]; i++){
                uint256 interest=(balance*a[1]+60000)/120000;
                if(i==a[2])t.total=(i-1)*emi+balance+interest;
                else balance=balance+interest-emi;
            }
        } else if(e.status==Status.Offered){
            require(e.agreement!=bytes32(0),"missing agreement");
            t.agreement=e.agreement;
        } else if(e.status==Status.Accepted || e.status==Status.Declined){
            require(e.agreement==t.agreement,"wrong agreement");
        } else if(e.status==Status.Funded){
            require(old==Status.Accepted || old==Status.Legacy,"consent required");
            require(a[4]==t.principal && a[5]==t.total,"funding mismatch");
            require(a[6]>=a[4],"insufficient balance");
            cash[e.loan]=Cash(a[6]-a[4],a[4]);
            emit Transfer(e.loan,true,a[4]);
        } else if(e.status==Status.Repaying){
            require(t.installments<t.months,"already paid");
            uint256 due=t.installments+1==t.months ? t.total-t.paid : t.emi;
            require(a[4]==due,"incorrect installment");
            require(a[6]>=due,"insufficient balance");
            cash[e.loan].borrower=a[6]-due;
            cash[e.loan].lender+=due;
            emit Transfer(e.loan,false,due);
            t.paid+=due; t.installments++;
        } else if(e.status==Status.Closed){
            if(a[4]>0){
                (uint256 balance, uint256 fee) = earlyPayoff(e.loan);
                require(a[0]==balance && a[4]==balance+fee, "incorrect payoff");
                require(a[6]>=a[4], "insufficient balance");
                cash[e.loan].borrower=a[6]-a[4];
                cash[e.loan].lender+=a[4];
                emit Transfer(e.loan,false,a[4]);
                t.paid+=a[4];
                t.total=t.paid;
            } else {
                require(t.paid==t.total && t.installments==t.months,"unpaid installments");
            }
        }
    }
    address public immutable issuer = msg.sender;
    bytes32[] private hashes;
    mapping(uint256 => Status) public statusOf;
    event Anchored(uint256 indexed position, bytes32 digest, uint256 indexed loan, Status status);

    function count() external view returns (uint256) {
        return hashes.length;
    }

    function range(uint256 start, uint256 size) external view returns (bytes32[] memory result) {
        result = new bytes32[](size);
        for (uint256 i; i < size; i++) result[i] = hashes[start+i];
    }

    function append(uint256 start, bytes32 previous, Entry[] calldata entries) external {
        require(msg.sender == issuer, "issuer only");
        require(start == hashes.length, "stale position");
        require(previous == (start == 0 ? bytes32(0) : hashes[start-1]), "wrong head");
        for (uint256 i; i < entries.length; i++) {
            Entry calldata e = entries[i];
            require(e.digest != bytes32(0), "empty digest");
            if (e.loan != 0) {
                Status old = statusOf[e.loan];
                require(
                    (old == Status.None && (e.status == Status.Approved || e.status == Status.Rejected || e.status==Status.Legacy)) ||
                    ((old==Status.Approved || old==Status.Legacy) && e.status==Status.Offered) ||
                    (old==Status.Offered && (e.status==Status.Accepted || e.status==Status.Declined)) ||
                    ((old==Status.Accepted || old==Status.Legacy) && e.status==Status.Funded) ||
                    ((old == Status.Funded || old == Status.Repaying) && e.status == Status.Defaulted) ||
                    (old == Status.Funded && e.status == Status.Repaying) ||
                    (old == Status.Repaying && (e.status == Status.Repaying || e.status == Status.Closed)),
                    "invalid transition"
                );
                account(e,old);
                statusOf[e.loan] = e.status;
            } else {
                require(e.status == Status.None, "missing loan id");
            }
            hashes.push(e.digest);
            emit Anchored(start+i, e.digest, e.loan, e.status);
        }
    }
}
