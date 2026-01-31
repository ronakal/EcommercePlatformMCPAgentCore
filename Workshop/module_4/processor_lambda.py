import json
import boto3
import time
import os
import sys
import urllib.request
import urllib.parse
import urllib.error
import uuid
from boto3.session import Session

def invoke_agent(query, region=None):
    """Invoke a single agent query and return the response"""
    if not region:
        boto_session = Session()
        region = boto_session.region_name
    
    try:
        # Get agent ARN from SSM
        ssm_client = boto3.client('ssm', region_name=region)
        agent_arn_response = ssm_client.get_parameter(Name='/agent/runtime/agent_arn')
        agent_arn = agent_arn_response['Parameter']['Value']
        
        # Get bearer token from Secrets Manager
        secrets_client = boto3.client('secretsmanager', region_name=region)
        response = secrets_client.get_secret_value(SecretId='agent/cognito/credentials')
        secret_value = response['SecretString']
        parsed_secret = json.loads(secret_value)
        bearer_token = parsed_secret['bearer_token']
        
    except Exception as e:
        return {
            'success': False,
            'error': f'Error retrieving credentials: {str(e)}',
            'status_code': 500
        }
    
    # Build URL
    escaped_agent_arn = urllib.parse.quote(agent_arn, safe='')
    url = f"https://bedrock-agentcore.{region}.amazonaws.com/runtimes/{escaped_agent_arn}/invocations?qualifier=DEFAULT"
    
    try:
        # Prepare request data
        data = json.dumps({"input": {"prompt": query}}).encode('utf-8')
        
        # Create request
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": f"Bearer {bearer_token}",
                "Content-Type": "application/json",
            },
        )
        
        # Make request
        with urllib.request.urlopen(req, timeout=120) as response:
            status_code = response.getcode()
            response_data = response.read().decode('utf-8')
            
            if status_code == 200:
                try:
                    parsed_response = json.loads(response_data)
                    return {
                        'success': True,
                        'data': parsed_response,
                        'status_code': status_code,
                        'query': query
                    }
                except json.JSONDecodeError:
                    return {
                        'success': True,
                        'data': response_data,
                        'status_code': status_code,
                        'query': query
                    }
            else:
                return {
                    'success': False,
                    'error': f'Unexpected status code: {status_code}',
                    'data': response_data[:500],
                    'status_code': status_code,
                    'query': query
                }
                
    except urllib.error.HTTPError as e:
        try:
            error_data = e.read().decode('utf-8')
            try:
                parsed_error = json.loads(error_data)
                error_message = parsed_error
            except json.JSONDecodeError:
                error_message = error_data
        except:
            error_message = str(e)
            
        return {
            'success': False,
            'error': f'HTTP Error: {e.code}',
            'data': error_message,
            'status_code': e.code,
            'query': query
        }
        
    except urllib.error.URLError as e:
        return {
            'success': False,
            'error': f'URL Error: {str(e)}',
            'status_code': 500,
            'query': query
        }
        
    except Exception as e:
        return {
            'success': False,
            'error': f'Unexpected error: {str(e)}',
            'status_code': 500,
            'query': query
        }

def extract_query_and_response(json_body):
    """Extract the original query and the assistant's response from Lambda result"""
    try:
        # Parse JSON if it's a string
        if isinstance(json_body, str):
            data = json.loads(json_body)
        else:
            data = json_body
        
        # Extract the query
        query = data.get('query', 'No query found')
        
        # Extract the response content
        response_text = None
        if data.get('success') and 'data' in data:
            output = data['data'].get('output', {})
            message = output.get('message', {})
            content = message.get('content', [])
            
            # Get the text from the first content item
            if content and len(content) > 0:
                response_text = content[0].get('text', 'No response text found')
        
        return {
            'query': query,
            'response': response_text,
            'success': data.get('success', False),
            'status_code': data.get('status_code'),
            'model': data.get('data', {}).get('output', {}).get('model'),
            'raw_data': data
        }
        
    except json.JSONDecodeError as e:
        return {
            'query': None,
            'response': None,
            'success': False,
            'error': f'JSON decode error: {str(e)}',
            'raw_data': json_body
        }
        
    except Exception as e:
        return {
            'query': None,
            'response': None,
            'success': False,
            'error': f'Extraction error: {str(e)}',
            'raw_data': json_body
        }

def send_websocket_message(api_gateway_management, connection_id, message_data):
    """Helper function to send WebSocket message with error handling"""
    try:
        api_gateway_management.post_to_connection(
            ConnectionId=connection_id,
            Data=json.dumps(message_data)
        )
        return True
    except api_gateway_management.exceptions.GoneException:
        print(f"Connection {connection_id} is gone")
        return False
    except Exception as e:
        print(f"Error sending WebSocket message: {str(e)}")
        return False

def lambda_handler(event, context):
    print(f"Background processor event: {json.dumps(event)}")
    
    # Extract data from the event
    connection_id = event.get('connection_id')
    user_message = event.get('user_message')
    websocket_endpoint = event.get('websocket_endpoint')
    
    if not all([connection_id, user_message, websocket_endpoint]):
        print("Missing required parameters")
        return {'statusCode': 400, 'body': 'Missing required parameters'}
    
    # Create WebSocket API management client
    api_gateway_management = boto3.client(
        'apigatewaymanagementapi',
        endpoint_url=websocket_endpoint
    )
    
    try:
        
        # Invoke the agent 
        print(f"Starting agent invocation for: {user_message}")
        result = invoke_agent(user_message)
        print(f'Agent result: {result}')
        
        # Extract the response
        extracted_result = extract_query_and_response(result)
        
        # Send final response
        if extracted_result['success'] and extracted_result['response']:
            final_response = extracted_result['response']
            response_type = 'response'
        else:
            final_response = f"Agent error: {extracted_result.get('error', 'Unknown error occurred')}"
            response_type = 'error'
        
        send_websocket_message(api_gateway_management, connection_id, {
            'type': response_type,
            'message': final_response,
            'timestamp': time.time(),
            'query': user_message
        })
        
        print(f"Successfully processed request for connection {connection_id}")
        return {'statusCode': 200, 'body': 'Processing completed'}
        
    except Exception as e:
        print(f"Error in background processing: {str(e)}")
        
        # Send error message to client
        send_websocket_message(api_gateway_management, connection_id, {
            'type': 'error',
            'message': f'Background processing failed: {str(e)}'
        })
        
        return {'statusCode': 500, 'body': f'Error: {str(e)}'}
