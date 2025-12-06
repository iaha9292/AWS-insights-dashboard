import boto3
import os
import json
from datetime import datetime, timezone, timedelta
rds = boto3.client("rds")
SLACK_WEBHOOK =  "<>" or os.getenv("SLACK_WEBHOOK_URL")

# Settings
# REQUIRED_TAGS = ["CreatedBy", "Purpose"]
REQUIRED_TAGS = []

OLD_DB_DAYS = 14
LARGE_INSTANCE_CLASSES = ["db.m5.2xlarge", "db.m5.4xlarge", "db.m6g.2xlarge", "db.m6g.4xlarge"]


def lambda_handler(event, context):
    dbs = rds.describe_db_instances()["DBInstances"]
    report_items = []
    missing_tag_items = []
    old_items = []
    large_items = []

    for db in dbs:
        db_id = db["DBInstanceIdentifier"]
        instance_class = db["DBInstanceClass"]
        engine = db["Engine"]
        status = db["DBInstanceStatus"]
        created_time = db.get("InstanceCreateTime")
        age_days = (datetime.now(timezone.utc) - created_time).days if created_time else None
        
        # Fetch tags
        arn = db["DBInstanceArn"]
        tags_resp = rds.list_tags_for_resource(ResourceName=arn)
        tags = {t["Key"]: t["Value"] for t in tags_resp.get("TagList", [])}
        
        # Required tags check
        missing = [tag for tag in REQUIRED_TAGS if tag not in tags]

        # Build report item
        report_items.append({
            "DBIdentifier": db_id,
            "Class": instance_class,
            "Engine": engine,
            "Status": status,
            "AgeDays": age_days,
            "Tags": tags,
            "MissingTags": missing
        })
        
        # Track missing tag items
        if missing:
            missing_tag_items.append(f"- *{db_id}* → Missing tags: {', '.join(missing)}")
        
        # Check old DBs
        if age_days and age_days > OLD_DB_DAYS:
            old_items.append(f"- *{db_id}* → {age_days} days old")
        
        # Check large instances
        if instance_class in LARGE_INSTANCE_CLASSES:
            large_items.append(f"- *{db_id}* → {instance_class} (High cost)")

    # Build Slack message
    slack_msg = build_slack_message(report_items, missing_tag_items, old_items, large_items)

    # Send to Slack
    send_to_slack(slack_msg)

    return {"status": "success", "db_count": len(report_items)}


def build_slack_message(all_items, missing_tag_items, old_items, large_items):
    total_dbs = len(all_items)
    missing_count = len(missing_tag_items)
    old_count = len(old_items)
    large_count = len(large_items)

    msg = f"""
*🌤️ Daily RDS Inventory Report — {datetime.now().strftime('%Y-%m-%d')}*

*Total DB Instances:* {total_dbs}
*Missing Required Tags:* {missing_count}
*Old DBs (> {OLD_DB_DAYS} days):* {old_count}
*Large Instances:* {large_count}

"""

    if missing_tag_items:
        msg += "*⚠️ Missing Tags:*\n" + "\n".join(missing_tag_items) + "\n\n"

    if old_items:
        msg += "*⏳ Old Databases:*\n" + "\n".join(old_items) + "\n\n"

    if large_items:
        msg += "*💰 High-Cost Instances:*\n" + "\n".join(large_items) + "\n\n"

    # Add summary table
    msg += "*📄 Full Database List:*\n"
    for item in all_items:
        msg += f"- `{item['DBIdentifier']}` | {item['Class']} | Age: {item['AgeDays']} days | Tags: {item['Tags']}\n"

    return msg


def send_to_slack(message):
    if not SLACK_WEBHOOK:
        raise ValueError("SLACK_WEBHOOK_URL environment variable is not set. Please set it with: set SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...")
    
    import urllib3
    # Disable SSL warnings and verification for corporate networks
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    http = urllib3.PoolManager(cert_reqs='CERT_NONE')

    payload = {"text": message}

    response = http.request(
        "POST",
        SLACK_WEBHOOK,
        body=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )

    if response.status != 200:
        raise Exception(f"Slack webhook failed: {response.status} - {response.data}")
    

if __name__ == "__main__":
    lambda_handler({}, {})
