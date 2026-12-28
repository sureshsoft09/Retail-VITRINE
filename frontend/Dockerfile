# Stage 1: Build the VitrineUI Vite SPA with live Cloud Run API URLs
FROM node:20-alpine AS builder

WORKDIR /app
COPY package*.json ./
RUN npm ci

COPY . .
RUN rm -f .env .env.local .env.production

ARG VITE_BFF_API_URL
ARG VITE_UCP_API_URL
ARG VITE_DEFAULT_PINCODE=98101

ENV VITE_BFF_API_URL=${VITE_BFF_API_URL} \
    VITE_UCP_API_URL=${VITE_UCP_API_URL} \
    VITE_DEFAULT_PINCODE=${VITE_DEFAULT_PINCODE}

RUN npm run build

# Stage 2: Serve via Nginx with SPA fallback (supports /shopper, /embed-demo, /embed/checkout/:id)
FROM nginx:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/build /usr/share/nginx/html

EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]
