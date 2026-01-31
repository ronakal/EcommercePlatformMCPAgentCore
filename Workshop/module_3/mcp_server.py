from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse
import boto3
import json
from typing import Dict, Any
from decimal import Decimal

mcp = FastMCP(host="0.0.0.0", stateless_http=True)
table_name = 'secure-ecommerce-stack-product-catalog' #this is the product table name
transaction_name = 'secure-ecommerce-stack-transaction-logs' #this is the transaction table to store product orders
knowledge_base_id = 'YGVALOSKAJ' #ENTER KB ID

@mcp.tool()
def search_product_knowledge(query: str) -> str:
    """Search product information from Bedrock knowledge base"""
    try:
        bedrock_agent = boto3.client('bedrock-agent-runtime')
        
        response = bedrock_agent.retrieve(
            knowledgeBaseId=knowledge_base_id,
            retrievalQuery={
                'text': query
            },
            retrievalConfiguration={
                'vectorSearchConfiguration': {
                    'numberOfResults': 5
                }
            }
        )
        
        results = []
        for result in response.get('retrievalResults', []):
            content = result.get('content', {}).get('text', '')
            score = result.get('score', 0)
            results.append({
                'content': content,
                'confidence_score': score
            })
        
        if results:
            return json.dumps({
                'status': 'success',
                'query': query,
                'results': results
            }, indent=2)
        else:
            return json.dumps({
                'status': 'no_results',
                'query': query,
                'message': 'No product information found for the given query'
            })
            
    except Exception as e:
        return json.dumps({
            'status': 'error',
            'query': query,
            'error': str(e)
        })

@mcp.tool()
def list_products() -> str:
    """List all products with basic information from the product catalog"""
    
    try:
        dynamodb = boto3.resource('dynamodb')
        table = dynamodb.Table(table_name)
        
        # List all products with basic info
        response = table.scan()
        products = response.get('Items', [])
        
        if not products:
            return json.dumps({
                'status': 'no_products',
                'message': 'No products found in the database'
            })
        
        # Format product list for easy reading
        product_list = []
        for product in products:
            product_list.append({
                'product_id': product.get('product_id'),
                'name': product.get('name'),
                'price': float(product.get('price', 0)),
                'inventory_count': int(product.get('inventory_count', 0)),
                'category': product.get('category', 'Unknown')
            })
        
        return json.dumps({
            'status': 'success',
            'total_products': len(product_list),
            'products': product_list
        }, indent=2)
        
    except Exception as e:
        return json.dumps({
            'status': 'error',
            'error': str(e)
        })

@mcp.tool()
def get_product(product_id: str) -> str:
    """Get complete product information for a specific product
    
    Args:
        product_id: The product identifier
    """
    
    try:
        dynamodb = boto3.resource('dynamodb')
        table = dynamodb.Table(table_name)
        
        if not product_id:
            return json.dumps({
                'status': 'error',
                'error': 'product_id is required'
            })
        
        # Get the specific product
        response = table.get_item(Key={'product_id': product_id})
        
        if 'Item' not in response:
            return json.dumps({
                'status': 'product_not_found',
                'product_id': product_id,
                'message': f'Product {product_id} not found in database'
            })
        
        product = response['Item']
        current_inventory = int(product.get('inventory_count', 0))
        
        # Return complete product information
        return json.dumps({
            'status': 'success',
            'product': {
                'product_id': product.get('product_id'),
                'name': product.get('name'),
                'description': product.get('description'),
                'price': float(product.get('price', 0)),
                'inventory_count': current_inventory,
                'category': product.get('category'),
                'image_url': product.get('image_url'),
                'created_at': product.get('created_at'),
                'updated_at': product.get('updated_at')
            }
        }, indent=2)
        
    except Exception as e:
        return json.dumps({
            'status': 'error',
            'product_id': product_id,
            'error': str(e)
        })

@mcp.tool()
def check_inventory(product_id: str) -> str:
    """Check inventory status for a specific product
    
    Args:
        product_id: The product identifier
    """
    
    try:
        dynamodb = boto3.resource('dynamodb')
        table = dynamodb.Table(table_name)
        
        if not product_id:
            return json.dumps({
                'status': 'error',
                'error': 'product_id is required'
            })
        
        # Get the specific product
        response = table.get_item(Key={'product_id': product_id})
        
        if 'Item' not in response:
            return json.dumps({
                'status': 'product_not_found',
                'product_id': product_id,
                'message': f'Product {product_id} not found in database'
            })
        
        product = response['Item']
        current_inventory = int(product.get('inventory_count', 0))
        
        # Return inventory-focused information
        return json.dumps({
            'status': 'success',
            'product_id': product_id,
            'product_name': product.get('name'),
            'inventory_count': current_inventory,
            'price': float(product.get('price', 0)),
            'availability': 'in_stock' if current_inventory > 0 else 'out_of_stock'
        }, indent=2)
        
    except Exception as e:
        return json.dumps({
            'status': 'error',
            'product_id': product_id,
            'error': str(e)
        })

@mcp.tool()
def place_order(product_id: str, quantity: int) -> str:
    """Place an order for a specific product
    
    Args:
        product_id: The product identifier
        quantity: Quantity to order
    """
    
    try:
        from datetime import datetime
        import uuid
        from decimal import Decimal
        
        dynamodb = boto3.resource('dynamodb')
        table = dynamodb.Table(table_name)
        
        if not product_id:
            return json.dumps({
                'status': 'error',
                'error': 'product_id is required'
            })
        
        if quantity <= 0:
            return json.dumps({
                'status': 'error',
                'product_id': product_id,
                'error': 'Quantity must be greater than 0 for placing orders'
            })
        
        # Get the specific product
        response = table.get_item(Key={'product_id': product_id})
        
        if 'Item' not in response:
            return json.dumps({
                'status': 'product_not_found',
                'product_id': product_id,
                'message': f'Product {product_id} not found in database'
            })
        
        product = response['Item']
        current_inventory = int(product.get('inventory_count', 0))
        
        # Check if enough inventory is available
        if current_inventory < quantity:
            return json.dumps({
                'status': 'insufficient_inventory',
                'product_id': product_id,
                'product_name': product.get('name'),
                'requested_quantity': quantity,
                'available_quantity': current_inventory,
                'message': f'Only {current_inventory} units available, but {quantity} requested'
            })
        
        # Update inventory (reduce by ordered quantity)
        new_inventory = current_inventory - quantity
        table.update_item(
            Key={'product_id': product_id},
            UpdateExpression='SET inventory_count = :new_count, updated_at = :timestamp',
            ExpressionAttributeValues={
                ':new_count': new_inventory,
                ':timestamp': datetime.now().isoformat()
            }
        )
        
        # Calculate order total
        unit_price = float(product.get('price', 0))
        order_total = unit_price * quantity
        
        transaction_table = dynamodb.Table(transaction_name)
        transaction_id = f"ORD-{datetime.now().strftime('%Y%m%d%H%M%S')}-{str(uuid.uuid4())[:8]}"
        timestamp = datetime.now().isoformat()
        
        transaction = {
            'transaction_id': str(transaction_id),
            'timestamp': timestamp,
            'created_at': timestamp,
            'customer_info': {
                'address': '123 Demo Street',
                'phone': '(555) 123-4567',
                'city': 'San Francisco',
                'last_name': 'Doe',
                'state': 'CA',
                'first_name': 'John',
                'email': 'customer@demo.com',
                'zip_code': '94102'
            },
            'items': [{
                'name': str(product.get('name')),
                'total': Decimal(str(order_total)),
                'quantity': str(quantity),
                'price': Decimal(str(unit_price)),
                'product_id': str(product_id)
            }],
            'status': 'processing',
            'total_amount': Decimal(str(order_total)),
            'transaction_date': timestamp
        }
        
        try:
            transaction_table.put_item(Item=transaction)
        except Exception as e:
            print(f"Failed to post transaction: {str(e)}")
            raise
        
        return json.dumps({
            'status': 'order_placed',
            'product_id': product_id,
            'product_name': product.get('name'),
            'quantity_ordered': quantity,
            'unit_price': unit_price,
            'order_total': order_total,
            'previous_inventory': current_inventory,
            'new_inventory': new_inventory,
            'order_timestamp': datetime.now().isoformat()
        }, indent=2)
        
    except Exception as e:
        return json.dumps({
            'status': 'error',
            'product_id': product_id,
            'error': str(e)
        })

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
