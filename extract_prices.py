"""Extract the unit prices used by the cost model from AWS's official price files.

Sources (all public, no account needed):
  * AWS Price List Bulk API offer files, region eu-central-1 (Frankfurt):
      https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<Service>/current/eu-central-1/index.json
  * The EC2 and EBS price maps that feed aws.amazon.com/ec2/pricing/on-demand/:
      https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/...

Usage:
  python extract_prices.py                 # download fresh files, write prices_eu-central-1.json
  python extract_prices.py --cache DIR     # read files already saved in DIR (same file names)

Every value written to the JSON carries the AWS description text and the
publication date of the file it came from, so each number in the report can be traced.
"""
import argparse
import datetime as dt
import gzip
import json
import os
import urllib.request

REGION = "eu-central-1"
REGION_NAME = "EU (Frankfurt)"
BULK = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{svc}/current/" + REGION + "/index.json"
EC2_MAP = ("https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/"
           "ec2-ondemand-without-sec-sel/EU%20(Frankfurt)/Linux/index.json")
EBS_MAP = "https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ebs.json"

BULK_SERVICES = ["AWSLambda", "AmazonApiGateway", "AWSELB", "AmazonECS",
                 "AmazonVPC", "AmazonDynamoDB", "AmazonCloudWatch", "AWSDataTransfer"]


def load(name, url, cache):
    if cache:
        with open(os.path.join(cache, name), "rb") as f:
            raw = f.read()
    else:
        req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def bulk_price(offer, usagetype, begin="0"):
    """Return (USD price, unit, description) for an on-demand usage type and tier start."""
    for sku, prod in offer["products"].items():
        if prod.get("attributes", {}).get("usagetype") != usagetype:
            continue
        for term in offer["terms"]["OnDemand"].get(sku, {}).values():
            for pd in term["priceDimensions"].values():
                if pd.get("beginRange", "0") == begin:
                    return float(pd["pricePerUnit"]["USD"]), pd["unit"], pd["description"]
    raise KeyError(usagetype)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", help="directory with previously downloaded price files")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "prices_eu-central-1.json"))
    a = ap.parse_args()

    offers = {s: load(s + ".json", BULK.format(svc=s), a.cache) for s in BULK_SERVICES}
    ec2 = load("ec2_page.json", EC2_MAP, a.cache)
    ebs = load("ebs.json", EBS_MAP, a.cache)

    out = {"region": REGION, "accessed": dt.date.today().isoformat(), "items": {}}

    def put(key, svc, usagetype, begin="0"):
        price, unit, desc = bulk_price(offers[svc], usagetype, begin)
        out["items"][key] = {"usd": price, "unit": unit, "description": desc,
                             "source": BULK.format(svc=svc),
                             "published": offers[svc].get("publicationDate")}

    put("lambda_request", "AWSLambda", "EUC1-Request-ARM")
    put("lambda_gbs_arm_tier1", "AWSLambda", "EUC1-Lambda-GB-Second-ARM")
    put("lambda_gbs_arm_tier2", "AWSLambda", "EUC1-Lambda-GB-Second-ARM", "7500000000")
    put("lambda_gbs_x86_tier1", "AWSLambda", "EUC1-Lambda-GB-Second")
    put("apigw_http_request", "AmazonApiGateway", "EUC1-ApiGatewayHttpRequest")
    put("apigw_http_request_over300m", "AmazonApiGateway", "EUC1-ApiGatewayHttpRequest", "300000000")
    put("apigw_rest_request", "AmazonApiGateway", "EUC1-ApiGatewayRequest")
    put("alb_hour", "AWSELB", "EUC1-LoadBalancerUsage")
    put("alb_lcu_hour", "AWSELB", "EUC1-LCUUsage")
    put("fargate_arm_vcpu_hour", "AmazonECS", "EUC1-Fargate-ARM-vCPU-Hours:perCPU")
    put("fargate_arm_gb_hour", "AmazonECS", "EUC1-Fargate-ARM-GB-Hours")
    put("public_ipv4_hour", "AmazonVPC", "EUC1-PublicIPv4:InUseAddress")
    put("vpc_interface_endpoint_hour", "AmazonVPC", "EUC1-VpcEndpoint-Hours")
    put("ddb_read_request_unit", "AmazonDynamoDB", "EUC1-ReadRequestUnits")
    put("ddb_write_request_unit", "AmazonDynamoDB", "EUC1-WriteRequestUnits")
    put("cw_logs_ingest_gb", "AmazonCloudWatch", "EUC1-DataProcessing-Bytes")

    # Data transfer out to the internet (first paid tier) lives under from/to attributes.
    dto = offers["AWSDataTransfer"]
    for sku, prod in dto["products"].items():
        at = prod["attributes"]
        if at.get("fromLocation") == REGION_NAME and at.get("toLocation") == "External" \
                and at.get("transferType") == "AWS Outbound":
            for term in dto["terms"]["OnDemand"][sku].values():
                for pd in term["priceDimensions"].values():
                    if pd["beginRange"] == "0":
                        out["items"]["dto_internet_gb"] = {
                            "usd": float(pd["pricePerUnit"]["USD"]), "unit": pd["unit"],
                            "description": pd["description"], "source": BULK.format(svc="AWSDataTransfer"),
                            "published": dto.get("publicationDate")}

    for k, v in ec2["regions"][REGION_NAME].items():
        it = v.get("Instance Type")
        if it in ("t4g.micro", "t4g.small", "t4g.medium", "t3.small"):
            out["items"]["ec2_" + it.replace(".", "_") + "_hour"] = {
                "usd": float(v["price"]), "unit": "Hrs", "description": k,
                "vcpu": v.get("vCPU"), "memory": v.get("Memory"), "source": EC2_MAP,
                "published": ec2["manifest"]["hawkFilePublicationDate"]}

    gp3 = ebs["regions"][REGION_NAME]["Storage General Purpose gp3 GB Mo"]
    out["items"]["ebs_gp3_gb_month"] = {"usd": float(gp3["price"]), "unit": "GB-Mo",
                                        "description": "Storage General Purpose gp3 GB Mo",
                                        "source": EBS_MAP,
                                        "published": ebs["manifest"]["hawkFilePublicationDate"]}

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    for k, v in out["items"].items():
        print(f"{k:32s} {v['usd']:<14g} {v['unit']:<18s} {v['published']}")


if __name__ == "__main__":
    main()
