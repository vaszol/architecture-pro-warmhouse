FROM gradle:8.5-jdk17-alpine

WORKDIR /app

COPY . .

RUN gradle build --no-daemon -x test

RUN ls -la build/libs/

EXPOSE 8081

CMD ["java", "-jar", "build/libs/temperature-api-1.0.0.jar"]