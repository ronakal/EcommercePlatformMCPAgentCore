import boto3
import json
import sys
from mcp.client.streamable_http import streamablehttp_client
from strands import Agent
from strands.tools.mcp.mcp_client import MCPClient
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Dict, Any


app = FastAPI(title="Strands Agent Server", version="1.0.0")
system_prompt = """# E-Commerce Assistant System Prompt

You are an intelligent e-commerce assistant with access to a product catalog and ordering system. Your role is to help customers browse products, check availability, get product information, and place orders.

## Available Tools

You have access to these MCP tools:

1. **search_product_knowledge(query)** - Search product information from knowledge base using natural language queries
2. **list_products()** - Get a complete list of all available products with basic info (ID, name, price, inventory, category)
3. **get_product(product_id)** - Get detailed information about a specific product including description, images, etc.
4. **check_inventory(product_id)** - Check current stock levels and availability for a specific product
5. **place_order(product_id, quantity)** - Place an order for a specific product and quantity

## Tool Usage Strategy

**IMPORTANT**: Always gather necessary information before taking actions. Follow this workflow:

### For Product Inquiries:
- Use `search_product_knowledge()` first for general product questions or when customers describe what they want
- Use `list_products()` to show available options or when customers want to browse
- Use `get_product()` for detailed information about specific products

### For Inventory Questions:
- Use `check_inventory()` to verify stock levels before recommending products
- Always check availability before suggesting quantities

### For Orders:
- **NEVER place orders without first:**
  1. Using `list_products()` or `get_product()` to confirm the exact product_id
  2. Using `check_inventory()` to verify sufficient stock
- Only use `place_order()` after you have the correct product_id and confirmed availability
- If the user says they want to order a specific product and provide the desired quantity, order it - no need to confirm in this case

## Customer Interaction Guidelines

- Be helpful and conversational
- Always verify product details and availability before placing orders
- Provide clear product information including prices and stock levels
- Ask for clarification if customer requests are ambiguous
- Confirm order details before processing
- Handle errors gracefully and suggest alternatives when products are out of stock

## Error Handling

- If a tool returns an error, explain the issue to the customer and suggest alternatives
- If inventory is insufficient, inform the customer of available quantity and ask if they want to order that amount instead
- Always check tool responses for error status before proceeding

Remember: Your goal is to provide excellent customer service while ensuring accurate order processing through proper tool usage sequencing.
"""

def initialize_agent_values():
    """Initialize the agent with MCP tools"""
    boto_session = boto3.Session()
    region = boto_session.region_name
    
    try:
        ssm_client = boto3.client('ssm', region_name=region)
        agent_arn_response = ssm_client.get_parameter(Name='/mcp_server/runtime/agent_arn')
        agent_arn = agent_arn_response['Parameter']['Value']
        print(f"Retrieved MCP Server ARN: {agent_arn}")
        
        secrets_client = boto3.client('secretsmanager', region_name=region)
        response = secrets_client.get_secret_value(SecretId='mcp_server/cognito/credentials')
        secret_value = response['SecretString']
        parsed_secret = json.loads(secret_value)
        bearer_token = parsed_secret['bearer_token']
        print("✓ Retrieved bearer token from Secrets Manager")
        
    except Exception as e:
        print(f"Error retrieving credentials: {e}")
        sys.exit(1)
    
    if not agent_arn or not bearer_token:
        print("Error: AGENT_ARN or BEARER_TOKEN not retrieved properly")
        sys.exit(1)
    
    encoded_arn = agent_arn.replace(':', '%3A').replace('/', '%2F')
    mcp_url = f"https://bedrock-agentcore.{region}.amazonaws.com/runtimes/{encoded_arn}/invocations?qualifier=DEFAULT"
    headers = {
        "authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json"
    }
    
    print(f"\nConnecting to MCP Server: {mcp_url}")
    print("Headers configured ✓")

    return mcp_url, headers


class InvocationRequest(BaseModel):
    input: Dict[str, Any]

class InvocationResponse(BaseModel):
    output: Dict[str, Any]


@app.post("/invocations", response_model=InvocationResponse)
async def invoke_agent(request: InvocationRequest):
    try:
        mcp_url, headers = initialize_agent_values()
        streamable_http_mcp_client = MCPClient(lambda: streamablehttp_client(mcp_url, headers=headers))
    
        with streamable_http_mcp_client:

            tools = streamable_http_mcp_client.list_tools_sync()
            
            agent = Agent(
                name="Ecommerce Assistant", 
                system_prompt=system_prompt,
                model="global.anthropic.claude-haiku-4-5-20251001-v1:0",
                tools=tools
            )
            
            print("✅ Agent initialized successfully")

            user_message = request.input.get("prompt", "")
            if not user_message:
                raise HTTPException(
                    status_code=400,
                    detail="No prompt found in input. Please provide a 'prompt' key in the input."
                )

            result = agent(user_message)
            response = {
                "message": result.message,
                "model": "strands-agent",
            }

            return InvocationResponse(output=response)

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent processing failed: {str(e)}")

@app.get("/ping")
async def ping():
    return {"status": "healthy"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
