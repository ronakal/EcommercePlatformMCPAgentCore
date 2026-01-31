import json
import boto3
import os

def lambda_handler(event, context):
    print(f"Event: {json.dumps(event)}")
    
    # Get WebSocket API management client
    api_gateway_management = boto3.client(
        'apigatewaymanagementapi',
        endpoint_url=os.environ['WEBSOCKET_API_ENDPOINT']
    )
    
    try:
        route_key = event.get('requestContext', {}).get('routeKey')
        connection_id = event.get('requestContext', {}).get('connectionId')
        
        if route_key == '$connect':
            print(f"Client connected: {connection_id}")
            return {'statusCode': 200}
        
        elif route_key == '$disconnect':
            print(f"Client disconnected: {connection_id}")
            return {'statusCode': 200}
        
        elif route_key == 'chat':
            # Parse the message
            body = json.loads(event.get('body', '{}'))
            user_message = body.get('message', 'No message provided')
            print(f"Processing message from {connection_id}: {user_message}")
            
            # Invoke the background processing Lambda asynchronously
            lambda_client = boto3.client('lambda')
            
            payload = {
                'connection_id': connection_id,
                'user_message': user_message,
                'websocket_endpoint': os.environ['WEBSOCKET_API_ENDPOINT']
            }
            
            try:
                lambda_client.invoke(
                    FunctionName=os.environ['BACKGROUND_PROCESSOR_FUNCTION_NAME'],  
                    InvocationType='Event',  
                    Payload=json.dumps(payload)
                )
                
                print(f"Successfully triggered background processing for connection {connection_id}")
                
            except Exception as invoke_error:
                print(f"Error invoking background processor: {str(invoke_error)}")
                api_gateway_management.post_to_connection(
                    ConnectionId=connection_id,
                    Data=json.dumps({
                        'type': 'error',
                        'message': f'Failed to start background processing: {str(invoke_error)}'
                    })
                )
            
            return {'statusCode': 200}
        
        else:
            return {'statusCode': 400, 'body': 'Unknown route'}
            
    except Exception as e:
        print(f"Error: {str(e)}")
        try:
            if connection_id:
                api_gateway_management.post_to_connection(
                    ConnectionId=connection_id,
                    Data=json.dumps({
                        'type': 'error',
                        'message': f'Error processing request: {str(e)}'
                    })
                )
        except:
            pass
        return {'statusCode': 500}
