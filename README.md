# When does serverless stop paying off?

Cost model for a SEN421 *Cloud Architecture and Services* course project (Fall 2026,
Istanbul Aydın University), Topic 12, Part B: serverless vs. always-on.

**Question.** For a bursty campus event-ticketing API in AWS `eu-central-1` (Frankfurt), at what
monthly request volume does a function deployment (AWS Lambda) become more expensive than an
always-on virtual machine or container deployment, and how sensitive is that point to function
memory, run time and the peak-to-average ratio of the traffic?

## Alternatives modelled

| | Design |
|---|---|
| A1 | API Gateway HTTP API + AWS Lambda (arm64, 512 MB) |
| A1b | Lambda function URL (no API Gateway) |
| A2 | One EC2 t4g.small, one Availability Zone |
| A3 | Auto Scaling group of ≥ 2 t4g.small in two AZs behind an Application Load Balancer |
| A4 | ECS on Fargate, ≥ 2 tasks (0.25 vCPU / 0.5 GB) in two AZs behind an ALB |

DynamoDB, CloudWatch Logs and data transfer out are the same in every design and are reported
once, outside the comparison.

## Files

| File | What it does |
|---|---|
| `extract_prices.py` | Downloads AWS's official price files (Price List Bulk API and the EC2/EBS price data) and writes `prices_eu-central-1.json`. No AWS account needed. |
| `prices_eu-central-1.json` | Every unit price used, with AWS's description and the publication date of the file it came from (accessed 7 Dec 2026). |
| `cost_model.py` | Monthly cost of each design, sizing rules for the always-on designs, break-even search, sensitivity runs. |
| `figures.py` | Charts used in the report. |
| `slide_figures.py` | Wider PNG versions of the charts for the presentation. |
| `results/` | CSV outputs and the full console output of the last run (`model_output.txt`). |

## Run it

```
pip install matplotlib
python extract_prices.py          # optional: refresh the prices (they change often)
python cost_model.py              # prints every number and writes results/*.csv
python cost_model.py --figures    # also draws the charts
```

## Main results (prices of 7 Dec 2026)

| Design | Monthly cost at 3 M requests |
|---|---|
| A1 Lambda + API Gateway | 4.00 USD |
| A1b Lambda + function URL | 0.40 USD |
| A2 one t4g.small | 19.57 USD |
| A3 VM group, two AZs + ALB | 66.42 USD |
| A4 Fargate, two AZs + ALB | 51.16 USD |

A1 becomes more expensive than one VM at about 11.4 M requests per month, and than the
two-AZ VM group at about 34.0 M. Fargate sized for tenfold peaks never breaks even.

## Assumptions

3 M requests/month, peak-to-average ratio 10, 512 MB and 120 ms per Lambda call, 10 ms of CPU per
request on a server, 60% target peak CPU, on-demand list prices without Savings Plans or tax. All
are parameters of `Case` in `cost_model.py`.

## Note on AI assistance

Parts of this code were written with an AI assistant (Claude); see the AI declaration in the
project report. All prices come from AWS's own price files, not from AI output.
