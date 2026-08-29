# Build stage
FROM node:20-alpine AS build

WORKDIR /app

# Адрес BFF вшивается в бандл на этапе сборки: react-scripts подставляет
# REACT_APP_* во время build, а не в рантайме.
ARG REACT_APP_BFF_URL=http://localhost:8001
ARG REACT_APP_CSRF_COOKIE=__Host-bp_csrf
ENV REACT_APP_BFF_URL=$REACT_APP_BFF_URL
ENV REACT_APP_CSRF_COOKIE=$REACT_APP_CSRF_COOKIE

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# Production stage
FROM nginx:alpine

COPY --from=build /app/build /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 3000
CMD ["nginx", "-g", "daemon off;"]
