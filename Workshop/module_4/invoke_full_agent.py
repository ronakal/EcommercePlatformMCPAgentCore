import boto3
import json
import sys
import requests
import urllib.parse
import uuid
from boto3.session import Session
import time

def main():
    boto_session = Session()
    region = boto_session.region_name

    print(f"Using AWS region: {region}")

    try:
        ssm_client = boto3.client('ssm', region_name=region)
        agent_arn_response = ssm_client.get_parameter(Name='/agent/runtime/agent_arn')
        agent_arn = agent_arn_response['Parameter']['Value']
        print(f"Retrieved Agent ARN: {agent_arn}")

        secrets_client = boto3.client('secretsmanager', region_name=region)
        response = secrets_client.get_secret_value(SecretId='agent/cognito/credentials')
        secret_value = response['SecretString']
        parsed_secret = json.loads(secret_value)
        bearer_token = parsed_secret['bearer_token']
        print("✓ Retrieved bearer token from Secrets Manager")

    except Exception as e:
        print(f"Error retrieving credentials: {e}")
        sys.exit(1)

    # URL encode the agent ARN
    escaped_agent_arn = urllib.parse.quote(agent_arn, safe='')
    url = f"https://bedrock-agentcore.{region}.amazonaws.com/runtimes/{escaped_agent_arn}/invocations?qualifier=DEFAULT"
    
    print(f"AgentCore URL: {url}")

    print(f"\n🤖 Testing AgentCore Runtime Agent with OAuth:")
    print("=" * 50)

    # Test queries (natural language)
    test_queries = [
        "tell me about the running shoes",
        "check inventory for product SPRT-001", 
        "list all available products",
        "place an order for 1 unit of product SPRT-001",
        "check inventory for SPRT-001 after the order",
        "get detailed information about product SPRT-001"
    ]

    for i, query in enumerate(test_queries, 1):
        try:
            print(f"\n➕ Test {i}: {query}")
            
            # Generate session ID (must be 33+ characters)
            session_id = f"test-session-{uuid.uuid4()}"
            
            # Set up OAuth headers
            headers = {
                "Authorization": f"Bearer {bearer_token}",
                "Content-Type": "application/json",
            }       

            invoke_response = requests.post(
                url,
                headers=headers,
                data=json.dumps({"input": {"prompt":query}}),
                timeout=120
            )

            # Handle response
            print(f"Status Code: {invoke_response.status_code}")
            time.sleep(5)
            
            if invoke_response.status_code == 200:
                try:
                    response_data = invoke_response.json()
                    print("✅ Response JSON:")
                    print(json.dumps(response_data, indent=2))
                except json.JSONDecodeError:
                    print("✅ Response Text:")
                    print(invoke_response.text)
                    
            elif invoke_response.status_code >= 400:
                print(f"❌ Error Response ({invoke_response.status_code}):")
                try:
                    error_data = invoke_response.json()
                    print(json.dumps(error_data, indent=2))
                except json.JSONDecodeError:
                    print(invoke_response.text)
            else:
                print(f"⚠️ Unexpected status code: {invoke_response.status_code}")
                print("Response text:")
                print(invoke_response.text[:500])

        except Exception as e:
            print(f"   Error: {e}")

        print("-" * 30)

    print("\n✅ Agent testing completed!")

if __name__ == "__main__":
    main()
