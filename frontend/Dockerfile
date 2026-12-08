FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build
FROM nginxinc/nginx-unprivileged:stable-alpine
COPY nginx.conf /opt/copilot/server.conf
COPY nginx-main.conf /opt/copilot/nginx.conf
COPY start-nginx.sh /opt/copilot/start-nginx.sh
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
CMD ["/bin/sh", "/opt/copilot/start-nginx.sh"]
